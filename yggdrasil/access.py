"""Short-lived local viewer sessions. Remote grants use a separate listener."""

from hashlib import sha256
from secrets import token_urlsafe
from threading import Lock
from time import monotonic


MODES = frozenset({"observer", "visitor", "admin"})


class LocalSessions:
    def __init__(self, *, clock=monotonic):
        self.clock = clock
        self.lock = Lock()
        self.records = {}

    @staticmethod
    def key(token):
        return sha256(token.encode("ascii")).digest()

    def issue(self, mode, previous=None):
        if not isinstance(mode, str) or mode not in MODES:
            raise ValueError("Unknown viewing mode.")
        now = self.clock()
        token = token_urlsafe(32)
        with self.lock:
            if previous:
                self.records.pop(self.key(previous), None)
            self.records = {key: record for key, record in self.records.items()
                            if now - record[1] < 1800 and now - record[2] < 43_200}
            if len(self.records) >= 128:
                self.records.pop(min(self.records, key=lambda key: self.records[key][1]))
            self.records[self.key(token)] = (mode, now, now)
        return token

    def authorize(self, token):
        if not token:
            return None
        key = self.key(token)
        now = self.clock()
        with self.lock:
            record = self.records.get(key)
            if not record:
                return None
            mode, used, issued = record
            if now - used >= 1800 or now - issued >= 43_200:
                self.records.pop(key, None)
                return None
            self.records[key] = (mode, now, issued)
        return mode
