"""Verify that rejected optional memory writes did not discard ordinary actions."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3


def audit(root):
    status = json.loads((root / "status.json").read_text(encoding="utf-8"))
    findings = []
    for result in status["results"]:
        if not result.get("complete"):
            continue
        stem = f"{result['scenario']}-{result['trial']}-{result['arm']}"
        world = root / f"{stem}.sqlite3"
        seed = root / f"{result['scenario']}-{result['trial']}-seed.sqlite3"
        trace = {item["id"] for item in (json.loads(line) for line in
                 (root / f"{stem}.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())}
        with closing(sqlite3.connect(f"file:{seed.as_posix()}?mode=ro", uri=True)) as db:
            seed_last = db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
        with closing(sqlite3.connect(f"file:{world.as_posix()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            for row in db.execute("SELECT id,origin,kind,details FROM events WHERE id>? ORDER BY id", (seed_last,)):
                details = json.loads(row["details"] or "{}")
                for rejection in details.get("optional_memory_rejections") or ():
                    field = rejection["field"]
                    table = {"prospective": "prospective_revisions", "association": "association_revisions"}[field]
                    mutation_rows = db.execute(f"SELECT count(*) FROM {table} WHERE event_id=?",
                                               (row["id"],)).fetchone()[0]
                    committed = (row["origin"] == "inhabitant" and row["id"] in trace
                                 and bool(details.get("choice")) and bool(details.get("decision")))
                    findings.append({"scenario": result["scenario"], "trial": result["trial"],
                                     "arm": result["arm"], "event_id": row["id"],
                                     "decision_id": details.get("decision"), "action_kind": row["kind"],
                                     "field": field, "reason": rejection["reason"],
                                     "ordinary_action_committed": committed,
                                     "rejected_mutation_rows": mutation_rows})
    return {"source_commit": status["source_commit"], "completed_arms_checked": sum(
                bool(row.get("complete")) for row in status["results"]),
            "optional_rejections": len(findings),
            "contract_holds": all(row["ordinary_action_committed"] and row["rejected_mutation_rows"] == 0
                                  for row in findings),
            "findings": findings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = audit(args.root.resolve())
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "findings"}, indent=2))
    if not result["contract_holds"]:
        parser.exit(1, "Optional memory contract failed.\n")


if __name__ == "__main__":
    main()
