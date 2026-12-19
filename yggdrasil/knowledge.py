"""Bounded catalog access to the verified Vesper Library Expansion 001 seed set."""

import hashlib
import json
import re
import threading
import zipfile
from pathlib import Path
from typing import Protocol


CATALOG_PAGE = 8
PASSAGE_CHARS = 1200
SEED_RELEASE = "vesper-library-expansion-001"
SEED_COUNT = 100
SEED_MANIFEST_SHA256 = "89fac2811d22d79f12b1eac3a5a344ca2c769a27200a5704d6c8160d42c01749"


class KnowledgeProvider(Protocol):
    def browse(self) -> list[dict]: ...
    def search(self, query: str) -> list[dict]: ...
    def read(self, resource_id: str) -> dict | None: ...


class LocalArchive:
    """Load only the approved 100-book manifest; never fall back to retired seed texts."""

    def __init__(self, data_dir=None):
        self.data_dir = Path(data_dir) if data_dir else Path(__file__).resolve().parent / "library_data"
        manifest_path = self.data_dir / "manifest.json"
        payload_path = self.data_dir / "texts.zip"
        try:
            manifest_bytes = manifest_path.read_bytes()
            if hashlib.sha256(manifest_bytes).hexdigest() != SEED_MANIFEST_SHA256:
                raise RuntimeError("The approved 100-book seed manifest failed its integrity check.")
            manifest = json.loads(manifest_bytes.decode("utf-8"))
            books = manifest["books"]
            if (manifest.get("release") != SEED_RELEASE or manifest.get("distinct_books") != SEED_COUNT
                    or len(books) != SEED_COUNT or len({book["id"] for book in books}) != SEED_COUNT):
                raise RuntimeError("The approved seed library must contain exactly 100 distinct works.")
            entries = {}
            for book in books:
                identifier = book["id"]
                if (not isinstance(identifier, str) or not re.fullmatch(r"library-001-[a-z0-9-]+", identifier)
                        or book.get("difficulty") != "Introductory"
                        or not isinstance(book.get("installed_sha256"), str)
                        or not re.fullmatch(r"[0-9a-f]{64}", book["installed_sha256"])
                        or not book.get("title") or not book.get("author")
                        or not str(book.get("license", "")).startswith("Public domain")):
                    raise RuntimeError("A seed book has incomplete identity or rights metadata.")
                entries[identifier] = book
            with zipfile.ZipFile(payload_path, "r") as bundle:
                names = bundle.namelist()
                expected = {f"{identifier}.txt" for identifier in entries}
                if len(names) != SEED_COUNT or set(names) != expected or bundle.testzip() is not None:
                    raise RuntimeError("The approved seed text bundle is incomplete or contains unexpected entries.")
        except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
            raise RuntimeError("The approved 100-book library is unavailable or malformed; no legacy fallback is used.") from exc
        self._entries = entries
        self._ordered = [entries[book["id"]] for book in books]
        self._payload_path = payload_path
        self._cache = {}
        self._lock = threading.RLock()

    def browse(self):
        return [{key: book[key] for key in ("id", "title", "author", "subject", "shelf", "difficulty",
                                             "description", "related_subjects", "historical_note", "license")}
                for book in self._ordered]

    def search(self, query):
        words = set(re.findall(r"\w+", query.casefold()))
        hits = []
        for book in self._ordered:
            item = self.read(book["id"])
            searchable = set(re.findall(r"\w+", " ".join((book["title"], book["author"], book["subject"],
                                                               book["description"], item["body"])).casefold()))
            if overlap := len(words & searchable):
                hits.append((overlap, book["number"], book))
        hits.sort(key=lambda result: (-result[0], result[1]))
        return [{key: book[key] for key in ("id", "title", "author", "subject", "shelf", "difficulty",
                                             "description", "related_subjects", "historical_note", "license")}
                for _, _, book in hits[:CATALOG_PAGE]]

    def read(self, resource_id):
        entry = self._entries.get(resource_id)
        if entry is None:
            return None
        with self._lock:
            cached = self._cache.get(resource_id)
            if cached is None:
                try:
                    with zipfile.ZipFile(self._payload_path, "r") as bundle:
                        raw = bundle.read(f"{resource_id}.txt")
                except (OSError, KeyError, zipfile.BadZipFile) as exc:
                    raise RuntimeError(f"Seed book payload unavailable: {resource_id}.") from exc
                if hashlib.sha256(raw).hexdigest() != entry["installed_sha256"]:
                    raise RuntimeError(f"Seed book payload failed its integrity check: {resource_id}.")
                try:
                    body = raw.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise RuntimeError(f"Seed book payload is not valid UTF-8: {resource_id}.") from exc
                cached = {
                    "id": entry["id"], "title": entry["title"], "author": entry["author"],
                    "subject": entry["subject"], "body": body, "provenance": entry["edition_url"],
                    "license": entry["license"], "historical_note": entry["historical_note"],
                    "difficulty": entry["difficulty"], "description": entry["description"],
                    "related_subjects": entry["related_subjects"],
                    "content_sha256": entry["installed_sha256"],
                }
                self._cache[resource_id] = cached
            return dict(cached)

    def passage(self, resource_id, offset=0):
        item = self.read(resource_id)
        if item is None:
            return None
        if type(offset) is not int or offset < 0 or offset >= max(1, len(item["body"])):
            raise ValueError("Reading position is outside this work.")
        start = min(offset, max(0, len(item["body"]) - 1))
        item["body"] = item["body"][start:start + PASSAGE_CHARS]
        item["offset"] = start
        item["has_more"] = start + PASSAGE_CHARS < len(self._cache[resource_id]["body"])
        return item
