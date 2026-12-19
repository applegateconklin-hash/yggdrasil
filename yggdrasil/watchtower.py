"""Private HTTPS pairing and device grants, stored separately from the world."""

from contextlib import closing
from hashlib import sha256
import hmac
import json
import re
from secrets import token_bytes, token_urlsafe
import sqlite3
from threading import Lock
from time import time
from urllib.parse import urlsplit


REMOTE_MODES = frozenset({"observer", "visitor", "mail", "foundry", "lab"})
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)
CODE = re.compile(r"[A-Za-z0-9_-]{16}", re.ASCII)
COOKIE = "__Host-yggdrasil"
IDLE_SECONDS = 1800
ABSOLUTE_SECONDS = 43_200

SCHEMA = """
CREATE TABLE IF NOT EXISTS deployment (id INTEGER PRIMARY KEY CHECK(id=1), world TEXT NOT NULL, origin TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY, label TEXT NOT NULL, modes TEXT NOT NULL, approved REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    digest TEXT PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    mode TEXT NOT NULL, issued REAL NOT NULL, touched REAL NOT NULL
);
"""


class PairingRejected(ValueError):
    pass


def safe_origin(value):
    parts = urlsplit(value)
    if (parts.scheme != "https" or not parts.hostname or not parts.hostname.isascii() or
            parts.username or parts.password or parts.path or parts.query or parts.fragment or
            ":" in parts.hostname or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,252}", parts.hostname)):
        raise ValueError("Use the exact HTTPS origin of the approved private proxy.")
    port = parts.port
    expected = f"https://{parts.hostname}" + (f":{port}" if port and port != 443 else "")
    if value != expected:
        raise ValueError("Use the canonical HTTPS origin without a trailing slash.")
    return expected


def digest(value):
    return sha256(value.encode("ascii")).hexdigest()


class DeviceAccess:
    def __init__(self, path, world, origin, *, clock=time, pairing_modes=REMOTE_MODES,
                 idle_seconds=IDLE_SECONDS, absolute_seconds=ABSOLUTE_SECONDS):
        self.path = path
        self.origin = safe_origin(origin)
        self.world = world
        self.pairing_modes = pairing_modes
        self.idle_seconds = idle_seconds
        self.absolute_seconds = absolute_seconds
        self.clock = clock
        self.lock = Lock()
        self.csrf_secret = token_bytes(32)
        self.challenges = {}
        self.waiting = {}
        self.failures = []
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.executescript(SCHEMA)
            deployment = db.execute("SELECT world,origin FROM deployment WHERE id=1").fetchone()
            if deployment and tuple(deployment) != (world, self.origin):
                raise ValueError("This device store belongs to a different world or HTTPS origin.")
            db.execute("INSERT OR IGNORE INTO deployment VALUES(1,?,?)", (world, self.origin))

    def connect(self):
        db = sqlite3.connect(self.path, timeout=3)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def expire_pairing(self, now):
        self.challenges = {key: item for key, item in self.challenges.items() if item["until"] > now}
        self.waiting = {key: item for key, item in self.waiting.items() if item["until"] > now}
        self.failures = [value for value in self.failures if now - value < 300]

    def challenge(self, modes):
        if (not isinstance(modes, list) or not modes or
                any(not isinstance(mode, str) or mode not in self.pairing_modes for mode in modes)):
            raise PairingRejected("Select at least one supported device permission.")
        with self.lock:
            now = self.clock()
            self.expire_pairing(now)
            if len(self.challenges) + len(self.waiting) >= 12:
                raise PairingRejected("Wait for an existing pairing request to expire.")
            token = token_urlsafe(12)
            self.challenges[digest(token)] = {"modes": sorted(set(modes)), "until": now + 300}
            return {"code": token, "expires_in": 300}

    def submit(self, code, label):
        if (not isinstance(code, str) or not CODE.fullmatch(code) or not isinstance(label, str)
                or not 1 <= len(label.strip()) <= 64 or any(ord(char) < 32 or ord(char) > 126 for char in label)):
            raise PairingRejected("Enter the pairing code and a device label.")
        with self.lock:
            now = self.clock()
            self.expire_pairing(now)
            if len(self.failures) >= 10:
                raise PairingRejected("Pairing attempts are rate-limited. Try again later.")
            choice = self.challenges.pop(digest(code), None)
            if choice is None:
                self.failures.append(now)
                raise PairingRejected("The pairing code has expired or was already used.")
            credential = token_urlsafe(32)
            pairing_id = token_urlsafe(18)
            confirmation = token_urlsafe(6)
            self.waiting[digest(credential)] = {
                "id": pairing_id, "confirmation": confirmation, "label": label.strip(), "modes": choice["modes"],
                "until": choice["until"], "approved": False,
            }
            return credential, confirmation

    def list_devices(self):
        with self.lock, closing(self.connect()) as db:
            self.expire_pairing(self.clock())
            pending = [
                {key: value for key, value in item.items() if key in {"id", "confirmation", "label", "modes"}}
                for item in self.waiting.values() if not item["approved"]
            ]
            devices = [{**dict(row), "modes": json.loads(row["modes"])}
                       for row in db.execute("SELECT id,label,modes,approved FROM devices ORDER BY approved DESC")]
            return {"pending": pending, "devices": devices}

    def approve(self, pairing_id):
        if not isinstance(pairing_id, str):
            raise PairingRejected("Invalid device request.")
        with self.lock, closing(self.connect()) as db, db:
            self.expire_pairing(self.clock())
            item = next((row for row in self.waiting.values() if row["id"] == pairing_id and not row["approved"]), None)
            if item is None:
                raise PairingRejected("The device request is no longer waiting.")
            if db.execute("SELECT count(*) FROM devices").fetchone()[0] >= 24:
                raise PairingRejected("Revoke an unused device before pairing another.")
            item["approved"] = True
            return {"approved": pairing_id}

    def pair_state(self, credential):
        if not credential or not TOKEN.fullmatch(credential):
            return {"pending": False}
        with self.lock:
            self.expire_pairing(self.clock())
            item = self.waiting.get(digest(credential))
            if item is None:
                return {"pending": False}
            return {"pending": True, "approved": item["approved"], "confirmation": item["confirmation"]}

    def activate(self, credential):
        if not credential or not TOKEN.fullmatch(credential):
            raise PairingRejected("Pair this device first.")
        with self.lock, closing(self.connect()) as db, db:
            now = self.clock()
            self.expire_pairing(now)
            key = digest(credential)
            item = self.waiting.get(key)
            if item is None or not item["approved"]:
                raise PairingRejected("Wait for approval on the Windows host.")
            if db.execute("SELECT count(*) FROM devices").fetchone()[0] >= 24:
                raise PairingRejected("Revoke an unused device before pairing another.")
            modes = item["modes"]
            mode = "observer"
            token = token_urlsafe(32)
            db.execute("INSERT INTO devices VALUES (?,?,?,?)",
                       (item["id"], item["label"], json.dumps(modes), now))
            db.execute("INSERT INTO sessions VALUES (?,?,?,?,?)", (digest(token), item["id"], mode, now, now))
            self.waiting.pop(key)
            return token, mode, modes

    def identify(self, token):
        if not token or not TOKEN.fullmatch(token):
            return None
        with self.lock, closing(self.connect()) as db, db:
            return self.lookup(db, token)

    def lookup(self, db, token):
        now = self.clock()
        hashed = digest(token)
        row = db.execute("SELECT s.*,d.modes FROM sessions s JOIN devices d ON d.id=s.device WHERE s.digest=?",
                         (hashed,)).fetchone()
        if row is None:
            return None
        if now - row["issued"] >= self.absolute_seconds or now - row["touched"] >= self.idle_seconds:
            db.execute("DELETE FROM sessions WHERE digest=?", (hashed,))
            return None
        if now - row["touched"] >= 30:
            db.execute("UPDATE sessions SET touched=? WHERE digest=?", (now, hashed))
        return row["mode"], row["device"], json.loads(row["modes"]), row["issued"]

    def switch(self, old_token, mode):
        if not old_token or not TOKEN.fullmatch(old_token):
            raise PairingRejected("Pair this device first.")
        with self.lock, closing(self.connect()) as db, db:
            old = self.lookup(db, old_token)
            if not old or (mode != "observer" and mode not in old[2]):
                raise PairingRejected("The device lacks that viewing permission.")
            token = token_urlsafe(32)
            db.execute("DELETE FROM sessions WHERE digest=?", (digest(old_token),))
            db.execute("INSERT INTO sessions VALUES (?,?,?,?,?)", (digest(token), old[1], mode, old[3], self.clock()))
            return token

    def revoke(self, identifier):
        if not isinstance(identifier, str) or len(identifier) != 24:
            raise PairingRejected("Invalid device identifier.")
        with self.lock, closing(self.connect()) as db, db:
            if not db.execute("DELETE FROM devices WHERE id=? RETURNING id", (identifier,)).fetchone():
                raise PairingRejected("The device is already disconnected.")
        return {"revoked": identifier}

    def invalidate(self):
        with self.lock, closing(self.connect()) as db, db:
            db.execute("DELETE FROM sessions")
            self.waiting.clear()
            self.challenges.clear()

    def csrf(self, token):
        return hmac.new(self.csrf_secret, token.encode("ascii"), sha256).hexdigest()

    def check_csrf(self, token, supplied):
        return bool(token and re.fullmatch(r"[0-9a-f]{64}", supplied)
                    and hmac.compare_digest(self.csrf(token), supplied))
