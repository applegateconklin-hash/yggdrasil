"""Reopen a private migrated snapshot twice under a cognition hold."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil

from tools.preserve import application_rows, capture, connect_readonly, file_digest
from yggdrasil.knowledge import LocalArchive
from yggdrasil.migrations import verify
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class UnavailableByDesign:
    calls = 0

    def complete(self, *_):
        self.calls += 1
        raise RuntimeError("Inference is forbidden on the private preservation copy.")

    def cancel(self):
        pass


def check(snapshot, output):
    snapshot = Path(snapshot).resolve(strict=True)
    output = Path(output).resolve()
    sealed = capture(snapshot, output, operation="upgrade")
    migrated = output / "world.sqlite3"
    work = output / "restart-rehearsal.sqlite3"
    shutil.copy2(migrated, work)
    heartbeat = sealed["event_high_water"] or 0
    with closing(connect_readonly(migrated)) as before:
        first = verify(before, full=True)
        protected = set(sealed["application_tables"]) - {"world", "visits", "live_turns", "events", "ia_jobs"}
        prior = application_rows(before, protected)
        events = application_rows(before, {"events"}, through_event=heartbeat)
    provider = UnavailableByDesign()
    for _ in range(2):
        with closing(Store(work, create=False, expected_world=sealed["world_id"])) as store:
            sim = Simulation(store, provider, LocalArchive(), held=True)
            try:
                if sim.snapshot()["identity"] != first["identity"]:
                    raise RuntimeError("The held backend did not recover the original identity.")
            finally:
                sim.stop()
    with closing(connect_readonly(work)) as reopened:
        later = verify(reopened, full=True)
        if (application_rows(reopened, protected) != prior
                or application_rows(reopened, {"events"}, through_event=heartbeat) != events):
            raise RuntimeError("An original protected application record changed during the held restart.")
        keys = ("identity", "relationship", "activity", "config", "tick", "place", "recent_readings", "intentions_offset")
        if any(first.get(key) != later.get(key) for key in keys) or provider.calls:
            raise RuntimeError("Held restart modified resident state or invoked cognition.")
    if file_digest(migrated) != sealed["backup_sha256"]:
        raise RuntimeError("The sealed migration was changed.")
    result = {"schema": sealed["verified_schema"], "same_lineage": True,
              "two_held_reopens": True, "identity_and_relationships_preserved": True,
              "memories_journals_creations_and_reading_preserved": True,
              "original_event_prefix_preserved": True, "inference_calls": provider.calls}
    (output / "restart-proof.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verified_baseline", type=Path)
    parser.add_argument("private_output", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.verified_baseline, args.private_output), indent=2))


if __name__ == "__main__":
    main()
