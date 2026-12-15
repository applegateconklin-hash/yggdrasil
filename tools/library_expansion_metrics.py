"""Report aggregate library activity from a read-only world snapshot."""
import argparse
from collections import Counter
from contextlib import closing
from itertools import groupby
import json
from pathlib import Path

from tools.preserve import connect_readonly

READ_ACTIONS = {"read", "read_unread", "next_page", "previous_page", "open_bookmark"}
FAILURES = {"rejected", "malformed", "inference_error", "internal_error"}


def measure(database, manifest, after, through=None):
    imported = {item["id"]: item["subject"] for item in manifest["books"]}
    with closing(connect_readonly(database)) as db:
        db.execute("BEGIN")
        if through is None:
            through = db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
        prior = {row[0] for row in db.execute(
            "SELECT DISTINCT kind FROM events WHERE id<=? AND origin='inhabitant'", (after,))}
        rows = db.execute("SELECT kind,details,origin FROM events WHERE id>? AND id<=? ORDER BY id",
                          (after, through)).fetchall()
    activity = [kind for kind, _, origin in rows if origin == "inhabitant"]
    local = set()
    visits = 0
    failures = Counter()
    longest_run = {}
    for kind, details, origin in rows:
        detail = json.loads(details)
        if kind == "resident_arrived" and origin == "world" and detail.get("place") == "library":
            visits += 1
        if kind in READ_ACTIONS and origin == "inhabitant":
            choice = detail.get("choice", "")
            if ":" in choice:
                local.add(choice.partition(":")[2])
        if kind in FAILURES and origin == "system":
            failures[kind] += 1
    for kind, group in groupby(activity):
        longest_run[kind] = max(longest_run.get(kind, 0), sum(1 for _ in group))
    additional_books = local & imported.keys()
    counts = Counter(activity)
    return {
        "after_event": after, "through_event": through, "library_arrivals": visits,
        "distinct_local_books_opened": len(local), "distinct_added_books_opened": len(additional_books),
        "added_subjects_opened": len({imported[key] for key in additional_books}),
        "local_catalog_browses": counts["browse"] + counts["catalog_next"],
        "local_searches": counts["search"], "archive_searches": counts["ia_search"],
        "new_completed_action_kinds": sorted(counts.keys() - prior),
        "attempt_failures_by_kind": dict(failures), "completed_actions_by_kind": dict(counts),
        "longest_run_by_kind": longest_run, "completed_actions": len(activity),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--after-event", required=True, type=int)
    parser.add_argument("--through-event", type=int)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf8"))
    print(json.dumps(measure(args.database, manifest, args.after_event, args.through_event), indent=2))


if __name__ == "__main__":
    main()
