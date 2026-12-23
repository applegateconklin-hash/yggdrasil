"""Reproduce the active-association retrieval boundary in a disposable world."""

from contextlib import closing
import json
from pathlib import Path

from tools.qualify_048_live import make_seed
from yggdrasil.actions import Actions, Rejected
from yggdrasil.associative import retrieve
from yggdrasil.knowledge import LocalArchive
from yggdrasil.store import Store
from yggdrasil.world_types import from_configuration


def main():
    root = Path("evidence/runs/ygg-048-retrieval-limit-01")
    root.mkdir(parents=True, exist_ok=True)
    path = root / "populated-0.sqlite3"
    if path.exists():
        path.unlink()
    make_seed(path, "populated", 0)
    with closing(Store(path, create=False)) as store, store.transaction() as db:
        state = store.state(db)
        cue = "home first arrival"
        oldest = db.execute("SELECT id FROM associations ORDER BY id LIMIT 1").fetchone()[0]
        before, audit_before = retrieve(db, state, store.resident_id, store.world_id, cue)
        definition = from_configuration(json.loads(db.execute(
            "SELECT configuration FROM world_definition WHERE id=1").fetchone()[0]))
        actions = Actions(store, LocalArchive(store), world_definition=definition)
        state["config"]["associative_memory"] = True
        addition = {"choice": "idle", "association": {
            "operation": "create", "subject_type": "idea", "subject_id": "unrelated-256",
            "wording": "Another unrelated thought.", "reason": "Fixture boundary probe."}}
        rejected = None
        try:
            actions.execute(db, state, addition, "fixture-boundary-rejected", {})
        except Rejected as exc:
            rejected = str(exc)
        latest = db.execute("SELECT max(id) FROM associations").fetchone()[0]
        actions.execute(db, state, {"choice": "idle", "association": {
            "operation": "release", "id": latest}}, "fixture-boundary-release", {})
        actions.execute(db, state, addition, "fixture-boundary-add", {})
        after, audit_after = retrieve(db, state, store.resident_id, store.world_id, cue)
        report = {
            "active_before": len(audit_before), "create_at_cap_rejected": rejected,
            "total_history_after": db.execute("SELECT count(1) FROM associations").fetchone()[0],
            "active_after": db.execute(
                "SELECT count(1) FROM associations WHERE disposition='active'").fetchone()[0],
            "considered_after": len(audit_after), "oldest_id": oldest,
            "oldest_considered_before": any(x["id"] == oldest for x in audit_before),
            "oldest_visible_before": any(x["association_id"] == oldest for x in before),
            "oldest_considered_after": any(x["id"] == oldest for x in audit_after),
            "oldest_visible_after": any(x["association_id"] == oldest for x in after),
        }
        store.save(db, state)
    (root / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
