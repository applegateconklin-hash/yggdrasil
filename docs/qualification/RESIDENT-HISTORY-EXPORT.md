# Resident history workbook qualification

**Verdict: PASS for the isolated development candidate.** Tested source: `041a818f495b3db4493edd6ba67c33b36ed9e0f6` on `codex/resident-history-export`, based on `6114e50261c0c3e30919eb345a09d9f54738ab8a`. No installed release, shortcut, or owner world was changed.

The local Administrator view now has one **Export complete resident history (XLSX)** button. The backend takes a consistent read-only SQLite snapshot and writes one standard `.xlsx` file. The workbook has an overview, 15 focused history sheets, 45 source-table sheets on the representative schema-17 snapshot, retained decision diagnostics, and long-text continuations. Focused sheets begin with event ID, decision ID, UTC, tick, and world ID; source sheets carry related identifiers when the source row has an event link.

## Checks

- Full CPU regression: `py -3.12 -m unittest discover -s tests -q` — **368 tests, 8 skipped, 0 failures** in 222.345 seconds.
- A previously preserved, read-only resident-world snapshot produced a workbook that opened with `openpyxl`. All **45** application-table sheet row counts matched their source tables, and Event History contained all **3,488** source events. No private records or identifiers are published here.
- A disposable fixture preserved a journal body exceeding one Excel cell in two Long Text chunks. The chunks reconstructed the exact original body and retained event ID, decision ID, and UTC. A fixture diagnostic retained its event and decision links.
- A controlled mock decision with an available memory recorded the recalled source-event links in its committed event details. The **Memory Retrievals** sheet reads these links. Earlier decisions did not persist exact retrieval links; those cannot be reconstructed.
- A real loopback HTTP test accepted the local Administrator workbook download, refused an Observer request with HTTP 403, and shut down the disposable backend cleanly.
- Installed Chrome headless rendered the Administrator button, clicked it once, and downloaded `yggdrasil-resident-history.xlsx`. The file was a valid workbook and the page reported no JavaScript errors.
- Final source passed `py_compile` and `git diff --check`. No qualification listener remained running.

## Staged release package

The release builder change at `bc8472a80a0039acf1586914842e94da1db274b7` includes the export guide with the tested application source. The exact-commit ZIP is `evidence/runs/history-export/YGGDRASIL-046.07a-history.1.zip` (13,894,078 bytes; SHA-256 `e48f71d10c92626586bd6ddf035b9dd52a2e2a02f8946a07ba3cc98774e5e513`). Its manifest identifies that commit, excludes runtime databases, and lists the guide. An extracted copy started on an isolated paused world, served the workbook export, and stopped cleanly. This is a staged package; installed release selection was not changed.

## Installed-044 replica rehearsal and recovery

A fresh, consistent read-only snapshot of the currently selected installed schema-17 world passed integrity and preservation checks. Its resident was present and paused, with no active visitor. The exact installed 044 code was copied without its data. The isolated old code started and stopped on a working copy. A separate copy migrated to schema 18 and started from the extracted history-export package; the Administrator workbook download succeeded. Every pre-existing application row and the world lineage matched the snapshot. A verified schema-17 rollback copy started under the old code. A second upgrade and package startup/export passed, with the same preservation comparison. The source snapshot bytes stayed unchanged. Private world records, paths, hashes, and counts remain in ignored local qualification storage.

For an owner-authorized installation window, pause and drain the then-current installed world, take a new verified SQLite backup, stage a separate schema-18 copy from it, and repeat the preservation comparison. Keep the 044 runtime, shortcut files, and schema-17 backup intact. Switch the verified runtime/database pair only after the staged checks pass; confirm readiness, resident and world identity, and the workbook download while paused. To roll back, first seal the candidate database and inspect it for newer resident records. When no newer world activity would be hidden, select the retained 044 runtime with its verified schema-17 copy and confirm operation. If newer records exist, preserve both copies for reconciliation before any reversal. The current installed process, database, and shortcuts were not changed in this rehearsal.

## Limits and corrected attempts

The export includes all database rows and all diagnostic records still retained by the optional MIMIR store, including records in its pending write queue. Older telemetry already expired or dropped is unavailable. Private model reasoning traces were never stored; available context summaries, outcomes, and token/timing metrics are included. The workbook names the source world ID so exports from different worlds can be compared without conflating overlapping event IDs.

An initial test command named nonexistent `tests.test_memory` and failed with `ModuleNotFoundError`; the existing `tests.test_cognitive_workspace` module passed 13 tests. The first long-text fixture omitted the required artifact parent row and failed its foreign-key check; the corrected fixture passed. The first browser attempt launched the backend with the Playwright virtual environment and exited before readiness. Diagnostic `python -m yggdrasil --help` in that environment identified `ModuleNotFoundError: No module named 'psutil'`. The browser rerun used the installed Python 3.12 backend and passed. These failures involved disposable tests only.
