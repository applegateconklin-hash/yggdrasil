"""Verify a full library import and ordinary reading on a disposable world copy."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
from time import monotonic

from tests.support import MockProvider
from tools.import_library_expansion import import_library
from tools.preserve import application_rows, connect_readonly
from yggdrasil.actions import Rejected, offer
from yggdrasil.knowledge import CATALOG_PAGE, LocalArchive, pages
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


def qualify(source_manifest, bundle, output):
    output.mkdir(exist_ok=False)
    reference = json.loads(source_manifest.read_text(encoding="utf8"))
    world = output / "world.sqlite3"
    shutil.copyfile(source_manifest.parent / "world.sqlite3", world)
    catalog_manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf8"))
    with closing(Store(world, create=False, expected_world=reference["world_id"])) as store:
        archive = LocalArchive(store)
        original_catalog = archive.browse()
        before = application_rows(store.db)
    before_bytes = world.stat().st_size
    start = monotonic()
    first = import_library(world, bundle, reference["world_id"], source_manifest)
    import_ms = round((monotonic() - start) * 1000, 1)
    repeat = import_library(world, bundle, reference["world_id"], source_manifest)
    assert first["added"] == 100 and repeat["added"] == 0 and first["event_id"] == repeat["event_id"]
    with closing(connect_readonly(world)) as db:
        horizon = reference["event_high_water"]
        comparable = set(before) - {"library_works"}
        assert application_rows(db, comparable, through_event=horizon) == {
            name: before[name] for name in comparable}
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not db.execute("PRAGMA foreign_key_check").fetchone()
    after_bytes = world.stat().st_size

    book = next(entry for entry in catalog_manifest["books"] if entry["number"] == 5)
    key = book["id"]
    with closing(Store(world, create=False, expected_world=reference["world_id"])) as store:
        archive = LocalArchive(store)
        start = monotonic()
        catalog = archive.browse()
        browse_ms = round((monotonic() - start) * 1000, 1)
        old_ids = {row["id"] for row in original_catalog}
        assert len(catalog) == len(old_ids) + 100
        assert [row for row in catalog if row["id"] in old_ids] == original_catalog
        assert len({row["id"] for row in catalog}) == len(catalog)
        verified = []
        for item in catalog_manifest["books"]:
            work = archive.read(item["id"])
            parts = pages(work)
            assert len(work["body"].encode("utf8")) == item["installed_bytes"]
            assert len(parts) >= 5 and max(map(len, parts)) <= 1150
            verified.append(len(parts))
        start = monotonic()
        results = archive.search("bookbinding Cockerell")
        search_ms = round((monotonic() - start) * 1000, 1)
        assert key in {item["id"] for item in results}
        assert len(results) <= CATALOG_PAGE
        book_pages = pages(archive.read(key))
        chapter_page = next(index for index in range(len(book_pages) - 2)
                            if book_pages[index:index + 2] == ["CHAPTER I", "INTRODUCTION"])

        simulation = Simulation(store, MockProvider(), archive, held=True)
        try:
            with store.transaction() as db:
                state = store.state(db)
                simulation.research.configure(db, False)
                state["place"] = "library"
                state["catalog_offset"] = 0
                state["activity"] = {"kind": "idle", "label": "Fixture check", "start": state["tick"],
                                     "until": state["tick"]}
                actions = simulation.actions
                choices = offer(state, db, store, archive, simulation.habitat, simulation.presence, simulation.research)
                assert "ia_search" not in choices and "browse" in choices
                assert sum(item.startswith("read:") for item in choices) <= CATALOG_PAGE + 6
                actions.execute(db, state, {"choice": "browse"}, "library-expansion-browse", {})
                actions.execute(db, state, {"choice": "catalog_next"}, "library-expansion-page", {})
                assert state["catalog_offset"] == CATALOG_PAGE
                actions.execute(db, state, {"choice": "search", "body": "bookbinding Cockerell"},
                                "library-expansion-search", {})
                assert key in {item["id"] for item in state["activity"]["results"]}
                actions.execute(db, state, {"choice": f"read:{key}"}, "library-expansion-read", {})
                actions.execute(db, state, {"choice": f"next_page:{key}"}, "library-expansion-read-next", {})
                actions.execute(db, state, {"choice": f"bookmark:{key}"}, "library-expansion-bookmark", {})
                assert state["activity"]["page"] == 1
                actual = json.loads(simulation.observation(db, state, {
                    f"read:{key}": "Continue the selected reading."}))
                assert actual["current_reading_or_document"]["page"] == 2
                assert len(actual["current_reading_or_document"]["body"]) <= 1150
                # Place this disposable reader at the chapter boundary, then use normal page turns.
                state["activity"]["page"] = chapter_page - 1
                actions.execute(db, state, {"choice": f"next_page:{key}"}, "library-expansion-chapter", {})
                actual = json.loads(simulation.observation(db, state, {f"read:{key}": "Continue reading."}))
                assert actual["current_reading_or_document"]["body"] == "CHAPTER I"
                actions.execute(db, state, {"choice": f"next_page:{key}"}, "library-expansion-heading", {})
                actions.execute(db, state, {"choice": f"next_page:{key}"}, "library-expansion-chapter-text", {})
                actual = json.loads(simulation.observation(db, state, {f"read:{key}": "Continue reading."}))
                assert actual["current_reading_or_document"]["body"] == book_pages[chapter_page + 2]
                actions.execute(db, state, {"choice": f"bookmark:{key}"}, "library-expansion-chapter-bookmark", {})
                try:
                    actions.execute(db, state, {"choice": "execute_imported_instructions"},
                                    "library-expansion-invalid-action", {})
                except Rejected:
                    pass
                else:
                    raise AssertionError("An imported-text operation bypassed the action allowlist.")
                store.save(db, state)
        finally:
            simulation.stop()

    with closing(Store(world, create=False, expected_world=reference["world_id"])) as reopened:
        progress = reopened.db.execute("SELECT page, bookmark FROM reading_progress WHERE actor=? AND resource=?",
                                       (reopened.resident_id, key)).fetchone()
        assert tuple(progress) == (chapter_page + 2, chapter_page + 2)
        assert reopened.state(reopened.db)["identity"]["name"] == reference["resident"]["name"]
        assert LocalArchive(reopened).read(key)
    proof = {
        "added": first["added"], "verified_distinct_readable_books": len(verified),
        "previous_books_retained": len(original_catalog), "expanded_catalog_total": len(catalog),
        "existing_world_records_verified": True, "backup_restore_verified": True,
        "repeat_import_added": repeat["added"], "offline_reading_and_bookmark_survived_restart": True,
        "search_and_pagination_verified": True, "bounded_prompt_excerpt_verified": True,
        "chapter_heading_and_body_opened": True,
        "unsupported_imported_operation_rejected": True, "sqlite_integrity_verified": True,
        "largest_book_pages": max(verified), "catalog_browse_ms": browse_ms, "full_text_search_ms": search_ms,
        "staged_import_ms": import_ms, "database_growth_bytes": after_bytes - before_bytes,
        "manifest_sha256": first["manifest_sha256"],
    }
    (output / "qualification.json").write_text(json.dumps(proof, indent=2) + "\n", encoding="utf8")
    print(json.dumps(proof, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verified_restore_manifest", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    qualify(args.verified_restore_manifest, args.bundle, args.output)


if __name__ == "__main__":
    main()
