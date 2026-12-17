"""Persistent public research queue and reader shared by Genesis and V1."""

from datetime import datetime, timezone
import hashlib
import json
from threading import Event, Thread
import time

from .internet_archive import ORIGIN, ArchiveError, Client, Settings, identifier
from .mimir import first_unlogged


TABLES = {"ia_runtime", "ia_books", "ia_text", "ia_jobs", "ia_search_cache", "ia_history", "ia_bookmarks", "ia_notes"}
MAX_DISCOVERIES = 240
CACHE_SECONDS = 6 * 3600
MAX_RETRIES = 2
PAPER_ID = "internet-archive"
OUTBOUND = {"ia_search", "ia_more", "ia_inspect", "ia_fetch"}
SUMMARY_FIELDS = ("id", "title", "author", "subject", "published", "publisher", "description", "rights", "url", "provenance")


def initialize(db):
    # Idempotent so the Genesis compatibility build can extend schema 1 with
    # isolated research tables that the V1 migration recognizes later.
    sql = (
        """CREATE TABLE IF NOT EXISTS ia_runtime (
            id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 0,
            active TEXT, last_topic TEXT, last_page INTEGER NOT NULL DEFAULT 1, last_results TEXT NOT NULL DEFAULT '[]',
            more INTEGER NOT NULL DEFAULT 0, retry_at REAL NOT NULL DEFAULT 0,
            byte_day TEXT NOT NULL DEFAULT '', bytes_used INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT ''
        )""",
        """CREATE TABLE IF NOT EXISTS ia_books (
            id TEXT PRIMARY KEY, info TEXT NOT NULL, rights_verified INTEGER NOT NULL DEFAULT 0,
            page INTEGER NOT NULL DEFAULT 0, shelf TEXT NOT NULL DEFAULT '', updated REAL NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS ia_text (
            book TEXT NOT NULL REFERENCES ia_books(id), page INTEGER NOT NULL, body TEXT NOT NULL,
            PRIMARY KEY(book,page)
        )""",
        """CREATE TABLE IF NOT EXISTS ia_jobs (
            event INTEGER PRIMARY KEY REFERENCES events(id), action TEXT NOT NULL,
            argument TEXT NOT NULL, page INTEGER NOT NULL DEFAULT 1, model TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0, next_at REAL NOT NULL DEFAULT 0
        )""",
        """CREATE UNIQUE INDEX IF NOT EXISTS ia_one_job ON ia_jobs((1))
            WHERE status IN ('queued','running')""",
        """CREATE TABLE IF NOT EXISTS ia_search_cache (
            key TEXT PRIMARY KEY, result TEXT NOT NULL, retrieved REAL NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS ia_history (
            event INTEGER PRIMARY KEY REFERENCES events(id), book TEXT NOT NULL REFERENCES ia_books(id),
            page INTEGER NOT NULL, digest TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS ia_bookmarks (
            book TEXT NOT NULL REFERENCES ia_books(id), page INTEGER NOT NULL, event INTEGER NOT NULL REFERENCES events(id),
            PRIMARY KEY(book,page)
        )""",
        """CREATE TABLE IF NOT EXISTS ia_notes (
            event INTEGER PRIMARY KEY REFERENCES events(id), book TEXT NOT NULL REFERENCES ia_books(id),
            page INTEGER NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, recommendation INTEGER NOT NULL DEFAULT 0
        )""",
    )
    for statement in sql:
        db.execute(statement)
    db.execute("INSERT OR IGNORE INTO ia_runtime(id) VALUES(1)")


def book_record(db, key):
    return db.execute("SELECT * FROM ia_books WHERE id=?", (key,)).fetchone()


def cached_summary(key, cached):
    """Allow older or incomplete metadata to remain stored without offering it as a book."""
    try:
        url = source_url(key)
        info = json.loads(cached)
    except (TypeError, ValueError):
        return None
    if (not isinstance(info, dict) or any(not isinstance(info.get(field), str) for field in SUMMARY_FIELDS)
            or info["id"] != key or not info["title"].strip() or info["url"] != url):
        return None
    return info


def result_ids(cached):
    try:
        values = json.loads(cached)
    except (TypeError, ValueError):
        return []
    return [value for value in values[:6] if isinstance(value, str)] if isinstance(values, list) else []


def book_pages(db, key):
    return db.execute("SELECT count(*) FROM ia_text WHERE book=?", (key,)).fetchone()[0]


def unread_page(db, key, total):
    read = {row[0] for row in db.execute("SELECT DISTINCT page FROM ia_history WHERE book=?", (key,))}
    return first_unlogged(total, read)


def selected(db):
    return db.execute("SELECT * FROM ia_runtime WHERE id=1").fetchone()


def section(db, key, page):
    row = db.execute("SELECT body FROM ia_text WHERE book=? AND page=?", (key, page)).fetchone()
    return row[0] if row else None


def discovered(db, limit=8):
    return list(db.execute("SELECT * FROM ia_books ORDER BY updated DESC LIMIT ?", (limit,)))


def job_pending(db):
    return bool(db.execute("SELECT 1 FROM ia_jobs WHERE status IN ('queued','running')").fetchone())


class Research:
    def __init__(self, store, settings=None, *, clock=time.time, client_factory=Client, held=False):
        self.store = store
        self.settings = settings or Settings()
        self.clock = clock
        self.wake = Event()
        self.stop = Event()
        self.client = client_factory(self.reserve, self.enabled, clock=clock, stop=self.stop)
        with store.transaction() as db:
            initialize(db)
            self.recover(db)
        self.worker = None
        if not held:
            self.activate()

    def activate(self):
        if self.worker is None:
            self.worker = Thread(target=self.run, name="yggdrasil-internet-archive", daemon=True)
            self.worker.start()

    def recover(self, db):
        db.execute("UPDATE ia_jobs SET status='queued' WHERE status='running'")
        self.wake.set()

    def pending(self):
        with self.store.lock:
            return job_pending(self.store.db)

    def close(self):
        self.stop.set()
        self.wake.set()
        if self.worker:
            self.worker.join(timeout=2)

    def enabled(self):
        if self.stop.is_set():
            return False
        with self.store.lock:
            return bool(selected(self.store.db)["enabled"]) if self.store.db else False

    def reserve(self, amount):
        if self.stop.is_set():
            raise ArchiveError("Internet Archive access is disabled.")
        day = datetime.fromtimestamp(self.clock(), timezone.utc).date().isoformat()
        with self.store.transaction() as db:
            config = selected(db)
            if not config["enabled"]:
                raise ArchiveError("Internet Archive access is disabled.")
            used = config["bytes_used"] if config["byte_day"] == day else 0
            if amount is None:
                return max(0, self.settings.daily_bytes - used)
            if used + amount > self.settings.daily_bytes:
                db.execute("UPDATE ia_runtime SET byte_day=?, bytes_used=? WHERE id=1", (day, self.settings.daily_bytes))
                return 0
            db.execute("UPDATE ia_runtime SET byte_day=?,bytes_used=? WHERE id=1", (day, used + amount))
            return self.settings.daily_bytes - used - amount

    def configure(self, db, enabled):
        if type(enabled) is not bool:
            raise ArchiveError("Choose whether Internet Archive access is enabled.")
        db.execute("UPDATE ia_runtime SET enabled=?,message=? WHERE id=1",
                   (int(enabled), "Internet Archive access enabled." if enabled else "Internet Archive access disabled."))
        if not enabled:
            db.execute("UPDATE ia_jobs SET status='cancelled' WHERE status IN ('queued','running')")
        self.wake.set()
        return {"enabled": enabled}

    @staticmethod
    def offline_collection(db, state):
        return not (state["config"].get("archive_only") and selected(db)["enabled"])

    def choices(self, state, db):
        if state["place"] not in {"home", "library"}:
            return {}
        config = selected(db)
        result = {}
        online = config["enabled"] and not job_pending(db) and config["retry_at"] <= self.clock()
        if online:
            result["ia_search"] = "Search Internet Archive online. Put a public subject, title or author key from research.searches in the topic field."
            if config["more"]:
                result["ia_more"] = "Ask for the next page of the same public search."
        current_ids = result_ids(config["last_results"])
        available = {
            row["id"]: row for row in (
                *(book_record(db, item) for item in current_ids), *discovered(db, 6)
            ) if row
        }
        for item, row in available.items():
            info = cached_summary(item, row["info"])
            if info is None:
                continue
            label = info["title"][:65]
            if online:
                status = row["rights_verified"]
                if status == 0 or (status == -1 and self.clock() - row["updated"] >= CACHE_SECONDS):
                    result[f"ia_inspect:{item}"] = f"Verify publication and public reading eligibility for {label}."
                elif status == 1 and not book_pages(db, item):
                    result[f"ia_fetch:{item}"] = f"Retrieve eligible text for {label}."
            total = book_pages(db, item)
            if total and row["rights_verified"] == 1:
                result[f"ia_open:{item}"] = f"Open {label} at saved page {row['page'] + 1} of {total}."
                unread = unread_page(db, item, total)
                if unread is not None:
                    result[f"ia_unread:{item}"] = f"Read page {unread + 1} of {label}, not yet recorded as read."
            if not row["shelf"]:
                result[f"ia_list:{item}"] = f"Save {label} to your reading list."
            if row["shelf"] != "bookshelf":
                result[f"ia_shelf:{item}"] = f"Put {label} on your personal bookshelf."
        item = config["active"]
        current = book_record(db, item) if item else None
        if current:
            result["ia_close"] = "Close the book and preserve its reading position."
        if current and current["rights_verified"] == 1 and cached_summary(item, current["info"]) is not None:
            total = book_pages(db, item)
            if current["page"] + 1 < total:
                result["ia_next"] = "Read the next passage from your open Archive book."
            if current["page"] > 0:
                result["ia_previous"] = "Return to the previous passage."
            if db.execute("SELECT 1 FROM ia_bookmarks WHERE book=? LIMIT 1", (item,)).fetchone():
                result["ia_resume_mark"] = "Return to the most recently saved bookmark in this book."
            result.update({
                "ia_bookmark": "Bookmark the current passage.",
                "ia_note": "Write a personal note about the current passage (title, body).",
                "ia_recommend": "Recommend the source to the owner in the reading journal (title, body).",
            })
        return result

    def act(self, db, store, state, kind, key, data, decision, metrics):
        config = selected(db)
        if kind in OUTBOUND and (not config["enabled"] or job_pending(db) or config["retry_at"] > self.clock()):
            raise ArchiveError("An Archive request cannot start right now.")
        if kind == "ia_search":
            key = data.get("topic")
            searches = self.settings.searches()
            if not isinstance(key, str) or key not in searches:
                raise ArchiveError("Choose a listed public search key. Private free text is not accepted.")
        if kind in {"ia_open", "ia_unread", "ia_inspect", "ia_fetch", "ia_list", "ia_shelf"}:
            identifier(key)
            row = book_record(db, key)
            if not row or cached_summary(key, row["info"]) is None:
                raise ArchiveError("Select a result you have already discovered.")
        stamp = self.clock()
        details = {"choice": data["choice"], "source": PAPER_ID, "decision": decision, "metrics": metrics,
                   "model": state["config"]["model"]}
        if kind == "ia_search":
            details["public_search"] = key
        elif key:
            details["book"] = key
        description = "Used the Internet Archive terminal."
        passage = None
        note = None
        page = 0
        if kind in OUTBOUND:
            arg, page = (config["last_topic"], config["last_page"] + 1) if kind == "ia_more" else (key, 1)
            if kind == "ia_more" and (not arg or not config["more"] or page > 4):
                raise ArchiveError("There is no later page for this search.")
            description = "Requested public Internet Archive results." if kind in {"ia_search", "ia_more"} else (
                "Requested verification of an Archive item." if kind == "ia_inspect" else "Requested eligible Archive text.")
        elif kind in {"ia_list", "ia_shelf"}:
            db.execute("UPDATE ia_books SET shelf=?,updated=? WHERE id=?",
                       ("bookshelf" if kind == "ia_shelf" else "reading_list", stamp, key))
            description = "Organized a discovered work in the virtual library."
        elif kind == "ia_close":
            db.execute("UPDATE ia_runtime SET active=NULL WHERE id=1")
            description = "Closed the Archive book and kept its place."
        else:
            if kind not in {"ia_open", "ia_unread"}:
                key = config["active"]
            row = book_record(db, key)
            if row is None or row["rights_verified"] != 1:
                raise ArchiveError("Open an eligible book first.")
            page = row["page"] + (1 if kind == "ia_next" else -1 if kind == "ia_previous" else 0)
            if kind == "ia_unread":
                page = unread_page(db, key, book_pages(db, key))
                if page is None:
                    raise ArchiveError("Every cached passage has already been read.")
            if kind == "ia_resume_mark":
                mark = db.execute("SELECT page FROM ia_bookmarks WHERE book=? ORDER BY event DESC LIMIT 1", (key,)).fetchone()
                if not mark:
                    raise ArchiveError("No saved bookmark for this book.")
                page = mark[0]
            passage = section(db, key, page)
            if passage is None:
                raise ArchiveError("This readable passage is unavailable.")
            details.update(book=key, page=page + 1)
            info = cached_summary(key, row["info"])
            if info is None:
                raise ArchiveError("The cached book metadata is incomplete.")
            if kind == "ia_bookmark":
                description = "Bookmarked a passage in " + info["title"] + "."
            elif kind in {"ia_note", "ia_recommend"}:
                title, body = data.get("title"), data.get("body")
                if (not isinstance(title, str) or not isinstance(body, str) or not title.strip() or not body.strip()
                        or len(title) > 100 or len(body) > 2000 or "\x00" in body + title
                        or any(0xD800 <= ord(char) <= 0xDFFF for char in body + title)):
                    raise ArchiveError("Enter a short title and original reading note.")
                note = (title.strip(), body.strip(), int(kind == "ia_recommend"))
                description = "Wrote a source-linked reading recommendation." if note[2] else "Wrote a source-linked reading note."
            else:
                details["new_passage"] = db.execute(
                    "SELECT 1 FROM ia_history WHERE book=? AND page=? LIMIT 1", (key, page)).fetchone() is None
                db.execute("UPDATE ia_books SET page=?,updated=? WHERE id=?", (page, stamp, key))
                db.execute("UPDATE ia_runtime SET active=? WHERE id=1", (key,))
                verb = "Read" if details["new_passage"] else "Revisited"
                description = f"{verb} passage {page + 1} of {info['title']}."
        event = store.event(db, state, "inhabitant", kind, description, **details)
        db.execute("INSERT INTO decisions VALUES(?,?,?)", (decision, event, state["config"]["model"]))
        if kind in OUTBOUND:
            db.execute("INSERT INTO ia_jobs(event,action,argument,page,model) VALUES(?,?,?,?,?)",
                       (event, kind, arg, page, state["config"]["model"]))
            self.wake.set()
        elif kind == "ia_bookmark":
            db.execute("INSERT INTO ia_bookmarks VALUES(?,?,?) ON CONFLICT(book,page) DO UPDATE SET event=excluded.event",
                       (key, page, event))
        elif note:
            db.execute("INSERT INTO ia_notes VALUES(?,?,?,?,?,?)", (event, key, page, *note))
            store.remember(db, event, "interpretation", f"Reading note at {source_url(key)}, passage {page + 1}: {note[1]}")
        elif passage is not None:
            proof = hashlib.sha256(passage.encode()).hexdigest()
            db.execute("INSERT INTO ia_history VALUES(?,?,?,?)", (event, key, page, proof))
            if details["new_passage"]:
                store.remember(db, event, "discovery",
                               f"Read a passage of {info['title']} ({source_url(key)}, passage {page + 1}).")
        activity_kind = "researching" if kind in OUTBOUND else (
            "writing" if note or kind in {"ia_shelf", "ia_list"} else "reading")
        if kind == "ia_close":
            activity_kind = "idle"
        state["activity"] = {"kind": activity_kind, "label": description, "start": state["tick"],
                             "until": state["tick"] + 4, "resource": PAPER_ID}
        store.save(db, state)
        return event, description

    def current_source(self, db, state):
        if state["activity"].get("resource") != PAPER_ID:
            return None
        key = selected(db)["active"]
        if not key:
            return None
        record = book_record(db, key)
        info = cached_summary(key, record["info"]) if record else None
        return {"book": key, "page": record["page"] + 1, "url": info["url"]} if info else None

    def projection(self, db, *, owner=False, at_terminal=True, include_passage=True):
        config = selected(db)
        report = {"enabled": bool(config["enabled"]), "message": config["message"]}
        if not at_terminal and not owner:
            return report
        report["pending"] = job_pending(db)
        current = book_record(db, config["active"]) if config["active"] else None
        if current and (info := cached_summary(current["id"], current["info"])) is not None:
            report["current"] = info | {
                "page": current["page"] + 1, "pages": book_pages(db, current["id"]),
            }
            if include_passage:
                report["current"]["passage"] = section(db, current["id"], current["page"])
        if owner:
            report["books"] = [
                info | {"page": row["page"] + 1, "pages": book_pages(db, row["id"]),
                                          "shelf": row["shelf"], "verified": row["rights_verified"] == 1,
                                          "unavailable": row["rights_verified"] == -1}
                for row in discovered(db, 60) if (info := cached_summary(row["id"], row["info"])) is not None
            ]
            report["notes"] = [{key: row[key] for key in row.keys() if key != "info"} | {
                "source": info["title"] if info else "Archive metadata unavailable",
                "url": info["url"] if info else None, "page": row["page"] + 1,
            } for row in db.execute(
                "SELECT n.*, b.info FROM ia_notes n JOIN ia_books b ON b.id=n.book ORDER BY event DESC LIMIT 40")
                for info in (cached_summary(row["book"], row["info"]),)]
            report["bookmarks"] = [dict(row) for row in db.execute("SELECT * FROM ia_bookmarks ORDER BY event DESC LIMIT 40")]
        else:
            if report["enabled"]:
                report["searches"] = {key: f"{field}: {text}" for key, (field, text) in self.settings.searches().items()}
                if config["last_topic"]:
                    report["last_search"] = {"topic": config["last_topic"], "result_page": config["last_page"],
                                             "more": bool(config["more"])}
                report["results"] = []
                for item in result_ids(config["last_results"])[:4]:
                    row = book_record(db, item)
                    if row and (info := cached_summary(item, row["info"])) is not None:
                        shown = {key: info[key] for key in ("id", "title", "author", "subject", "published", "publisher")}
                        shown.update(description=info["description"][:160], eligibility_verified=row["rights_verified"] == 1,
                                     unavailable=row["rights_verified"] == -1,
                                     cached_pages=book_pages(db, row["id"]))
                        report["results"].append(shown)
        return report

    def run(self):
        while not self.stop.is_set():
            task = None
            now = self.clock()
            with self.store.lock:
                config = selected(self.store.db)
                ready = config["enabled"] and config["retry_at"] <= now
            if ready:
                with self.store.transaction() as db:
                    config = selected(db)
                    if not config["enabled"] or config["retry_at"] > now:
                        continue
                    row = db.execute("SELECT * FROM ia_jobs WHERE status='queued' AND next_at<=? LIMIT 1", (now,)).fetchone()
                    if row:
                        task = dict(row)
                        db.execute("UPDATE ia_jobs SET status='running',attempts=attempts+1 WHERE event=?", (row["event"],))
            if task:
                try:
                    result = self.fetch(task)
                    if not self.stop.is_set():
                        self.accept(task, result)
                except ArchiveError as exc:
                    if not self.stop.is_set():
                        self.reject(task, exc)
            else:
                self.wake.wait(1.0)
                self.wake.clear()

    def fetch(self, task):
        kind, arg, page, model = task["action"], task["argument"], task["page"], task["model"]
        if kind in {"ia_search", "ia_more"}:
            choice = self.settings.searches().get(arg)
            if choice is None:
                raise ArchiveError("This public search key is no longer configured.")
            cache_key = arg + ":" + str(page)
            with self.store.lock:
                row = self.store.db.execute("SELECT result,retrieved FROM ia_search_cache WHERE key=?", (cache_key,)).fetchone()
                if row and self.clock() - row["retrieved"] < CACHE_SECONDS:
                    return json.loads(row["result"])
            return self.client.search(*choice, page, model)
        if kind == "ia_inspect":
            from .internet_archive import MAX_DOWNLOAD, MAX_METADATA, eligible_file
            item = identifier(arg)
            metadata = self.client.json_response(f"/metadata/{item}", "", model, MAX_METADATA)
            summary, _, _, _ = eligible_file(metadata, item, MAX_DOWNLOAD)
            return {"info": summary}
        if kind == "ia_fetch":
            return self.client.book(arg, model)
        raise ArchiveError("An unsupported research request was refused.")

    def active_job(self, db, task):
        row = db.execute("SELECT status,attempts FROM ia_jobs WHERE event=?",
                         (task["event"],)).fetchone()
        # Claim snapshots are taken before attempts increments. A recovered or
        # retried job may be running again under the same request event, but an
        # older completion must not affect that newer generation.
        return bool(row and row["status"] == "running" and
                    row["attempts"] == task["attempts"] + 1 and selected(db)["enabled"])

    def accept(self, task, result):
        with self.store.transaction() as db:
            if not self.active_job(db, task):
                return
            now = self.clock()
            arg = task["argument"]
            receipt = {}
            if task["action"] in {"ia_search", "ia_more"}:
                books = []
                for info in result["books"]:
                    key = info["id"]
                    if not book_record(db, key):
                        count = db.execute("SELECT count(*) FROM ia_books").fetchone()[0]
                        if count >= MAX_DISCOVERIES:
                            break
                        db.execute("INSERT INTO ia_books(id,info,updated) VALUES (?,?,?)",
                                   (key, json.dumps(info, ensure_ascii=False), now))
                    books.append(key)
                prior = selected(db)
                receipt["changed"] = not (prior["last_topic"] == arg and prior["last_page"] == task["page"]
                                          and result_ids(prior["last_results"]) == books)
                db.execute("INSERT OR REPLACE INTO ia_search_cache VALUES (?,?,?)",
                           (arg + ":" + str(task["page"]), json.dumps(result, ensure_ascii=False), now))
                db.execute("DELETE FROM ia_search_cache WHERE key NOT IN "
                           "(SELECT key FROM ia_search_cache ORDER BY retrieved DESC LIMIT 32)")
                db.execute("UPDATE ia_runtime SET last_topic=?,last_page=?,last_results=?,more=?,message=? WHERE id=1",
                           (arg, task["page"], json.dumps(books), int(result["more"]),
                            f"Archive returned {len(books)} results with public rights declarations."
                            if receipt["changed"] else f"Archive returned the same {len(books)} results."))
            else:
                content = result.get("sections")
                if content:
                    incoming = sum(len(part.encode("utf-8")) for part in content)
                    stored = db.execute("SELECT COALESCE(sum(length(CAST(body AS BLOB))),0) FROM ia_text WHERE book != ?",
                                        (arg,)).fetchone()[0]
                    if stored + incoming > self.settings.cache_bytes:
                        raise ArchiveError("The Archive text cache is full. Existing books and notes were kept.")
                    # An already cached book is never rewritten under a published bookmark.
                    if not book_pages(db, arg):
                        db.executemany("INSERT INTO ia_text VALUES (?,?,?)",
                                       [(arg, page, part) for page, part in enumerate(content)])
                    label = "Eligible text is ready. Open the book to begin reading."
                else:
                    label = "Publication and public reading eligibility verified."
                db.execute("UPDATE ia_books SET info=?,rights_verified=1,updated=? WHERE id=?",
                           (json.dumps(result["info"], ensure_ascii=False), now, arg))
                db.execute("UPDATE ia_runtime SET message=? WHERE id=1", (label,))
            label = selected(db)["message"]
            self.store.event(db, self.store.state(db), "system", "archive_result", label,
                             source=PAPER_ID, request_event=task["event"], **receipt)
            db.execute("UPDATE ia_jobs SET status='complete' WHERE event=?", (task["event"],))
            db.execute("DELETE FROM ia_jobs WHERE status IN ('complete','failed','cancelled') "
                       "AND event NOT IN (SELECT event FROM ia_jobs ORDER BY event DESC LIMIT 32)")

    def reject(self, task, error):
        with self.store.transaction() as db:
            if not self.active_job(db, task):
                return
            attempts = task["attempts"] + 1
            now = self.clock()
            retry = max(now + (25 * 2 ** (attempts - 1)), error.retry or 0) if error.temporary else now
            next_status = "queued" if error.temporary and attempts <= MAX_RETRIES else "failed"
            db.execute("UPDATE ia_jobs SET status=?,next_at=? WHERE event=?", (next_status, retry, task["event"]))
            if task["action"] == "ia_inspect" and not error.temporary:
                db.execute("UPDATE ia_books SET rights_verified=-1,updated=? WHERE id=? AND rights_verified<=0",
                           (now, task["argument"]))
            if next_status == "failed":
                self.store.event(db, self.store.state(db), "system", "archive_unavailable", str(error)[:280],
                                 source=PAPER_ID, request_event=task["event"])
            db.execute("UPDATE ia_runtime SET retry_at=MAX(retry_at,?),message=? WHERE id=1",
                       (retry, str(error)[:280]))


def source_url(key):
    return ORIGIN + "/details/" + identifier(key)
