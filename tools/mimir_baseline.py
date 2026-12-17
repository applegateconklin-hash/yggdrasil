"""Measure durable MIMIR actions without opening a writable world connection."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime
import hashlib
from itertools import groupby
import json
from pathlib import Path
from statistics import median

from tools.preserve import connect_readonly
from tools.mimir_themes import recurrent_topics
from yggdrasil.memory import passage_signature, similar


def measure(path, after=0, through=None):
    with closing(connect_readonly(path)) as db:
        # All queries share the same SQLite snapshot, including committed WAL data.
        db.execute("BEGIN")
        high = through if through is not None else db.execute("SELECT COALESCE(max(id),0) FROM events").fetchone()[0]
        rows = db.execute(
            "SELECT id, utc, kind, details FROM events WHERE origin='inhabitant' AND id>? AND id<=? ORDER BY id",
            (after, high)).fetchall()
        events = [(identifier, datetime.fromisoformat(stamp), kind, json.loads(details))
                  for identifier, stamp, kind, details in rows]
        journals = db.execute("SELECT title,body FROM artifacts WHERE kind='reflect' AND event_id>? AND event_id<=? "
                              "ORDER BY event_id", (after, high)).fetchall()
        bodies, repeat = [], 0
        for _, body in journals:
            signature = passage_signature(body)
            repeat += any(similar(signature, previous) for previous in bodies[-32:])
            bodies.append(signature)
        titles = Counter(" ".join(passage_signature(title)[0]) for title, _ in journals)
        original_passages = dict(db.execute(
            "SELECT m.event_id,m.content FROM memories m JOIN events e ON e.id=m.event_id "
            "WHERE e.id>? AND e.id<=? AND e.kind IN ('read','next_page','previous_page','open_bookmark') "
            "AND m.kind='discovery'", (after, high)))
        reads, pages, repeated_reads, sight = Counter(), set(), 0, set()
        moves, dwell, repeats, catalog_repeats = [], {}, Counter(), 0
        token_counts = []
        for index, (identifier, stamp, kind, details) in enumerate(events):
            choice = details.get("choice", kind)
            if kind == "move":
                moves.append(stamp)
            if kind in {"inspect", "observe", "observe_wildlife", "collect", "plant", "tend", "read_note", "make",
                        "place_piece"}:
                sight.add(choice)
            if kind in {"read", "read_unread", "next_page", "previous_page", "open_bookmark"}:
                key = choice.partition(":")[2]
                reads[key] += 1
                page = details.get("page")
                if page is None and identifier in original_passages:
                    page = hashlib.sha256(original_passages[identifier].encode()).hexdigest()
                if page is not None:
                    repeated_reads += int((key, page) in pages or details.get("new_passage") is False)
                    pages.add((key, page))
            catalog_repeats += details.get("catalog_result", {}).get("changed") is False
            if index + 1 < len(events):
                dwell.setdefault(kind, []).append((events[index + 1][1] - stamp).total_seconds())
            used = details.get("metrics", {}).get("prompt_eval_count")
            if isinstance(used, int):
                token_counts.append(used)
        for kind, run in groupby(events, key=lambda event: event[2]):
            repeats[kind] = max(repeats[kind], sum(1 for _ in run))
        kinds = Counter(event[2] for event in events)
        defects = dict(db.execute(
            "SELECT kind,count(*) FROM events WHERE origin='system' AND id>? AND id<=? "
            "AND kind IN ('rejected','malformed','inference_error','internal_error','archive_unavailable') GROUP BY kind",
            (after, high)))
        archive_reads, archive_passages = db.execute(
            "SELECT count(*),count(DISTINCT book || ':' || page) FROM ia_history WHERE event>? AND event<=?",
            (after, high)).fetchone()
        archive_receipts = dict(db.execute(
            "SELECT j.action,count(*) FROM ia_jobs j WHERE j.status='complete' AND j.event>? AND j.event<=? "
            "GROUP BY j.action", (after, high)))
        has_intentions = db.execute("SELECT 1 FROM sqlite_master WHERE name='intentions'").fetchone()
        linked_completion = (db.execute(
            """SELECT count(*) FROM intentions i
            WHERE i.status='completed' AND i.updated_event>? AND i.updated_event<=? AND EXISTS (
                SELECT 1 FROM events e WHERE e.id>i.id AND e.id<i.updated_event AND e.origin='inhabitant'
                  AND ((substr(i.link,1,9)='artifact:' AND e.kind IN ('revise','finish_draft')
                        AND json_extract(e.details,'$.choice')=e.kind || ':' || substr(i.link,10))
                    OR (substr(i.link,1,5)='book:' AND json_extract(e.details,'$.new_passage')=1
                        AND substr(json_extract(e.details,'$.choice'),instr(json_extract(e.details,'$.choice'),':')+1)
                            =substr(i.link,6))
                    OR (substr(i.link,1,8)='archive:' AND json_extract(e.details,'$.book')=substr(i.link,9)
                        AND json_extract(e.details,'$.new_passage')=1)))""", (after, high)).fetchone()[0]
                             if has_intentions else 0)
    return {
        "after_event": after, "through_event": high, "actions": len(events),
        "span_minutes": round((events[-1][1] - events[0][1]).total_seconds() / 60, 2) if events else 0,
        "kinds": dict(kinds), "longest_run_by_kind": dict(repeats),
        "last_move_to_end_minutes": round((events[-1][1] - moves[-1]).total_seconds() / 60, 2) if moves else None,
        "local_book_read_counts": sorted(reads.values(), reverse=True), "distinct_local_passages": len(pages),
        "repeated_local_passages": repeated_reads, "unchanged_local_catalog_results": catalog_repeats,
        "unique_environment_interactions": len(sight), "archive_reads": archive_reads,
        "distinct_archive_passages": archive_passages, "completed_archive_requests": archive_receipts,
        "journal_title_reuses": len(journals) - len(titles), "near_duplicate_journals": repeat,
        "topic_recurrent_journals": recurrent_topics([body for _, body in journals]),
        "linked_completed_intentions": linked_completion, "failure_counts": defects,
        "median_seconds_until_next_action": {kind: round(median(values), 2) for kind, values in dwell.items()},
        "median_prompt_tokens": round(median(token_counts), 1) if token_counts else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--after-event", type=int, default=0)
    parser.add_argument("--through-event", type=int)
    args = parser.parse_args()
    print(json.dumps(measure(args.database, args.after_event, args.through_event), indent=2))


if __name__ == "__main__":
    main()
