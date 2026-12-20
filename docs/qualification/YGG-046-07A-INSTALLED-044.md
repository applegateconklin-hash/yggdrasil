# YGG-046-07A installed 044 isolated upgrade rehearsal

**Verdict: PASS for isolated installed-044 qualification. No production activation.**

The exact installed 044 code was copied with `tools/replicate_installed_044.py` into a disposable replica. A fresh, consistent SQLite backup was then made read-only from the currently selected installed schema-17 world. The resident was present, paused, and the visitor was inactive in the snapshot. The backup and all replica databases stayed in ignored local qualification storage; private identity, paths, row counts, and content are not published.

## Results

- The isolated 044 replica started on schema 17, reported ready with its world selected, and shut down through the local Administrator API.
- `tools.preserve upgrade` migrated a separate copy from schema 17 to schema 18. Integrity, foreign keys, legacy tables, world lineage, and every pre-existing application row passed the preservation comparison.
- The unified candidate at source commit `6114e50261c0c3e30919eb345a09d9f54738ab8a` started the upgraded copy on schema 18 and shut down cleanly. The full comparison of pre-existing rows still passed afterward.
- `tools.preserve rollback` produced a separately verified schema-17 recovery copy. The installed 044 replica started and shut down cleanly against that copy.
- A second schema-17-to-18 upgrade passed, and the candidate started and shut down cleanly against the repeat-upgraded copy. The original row and lineage comparison passed again.
- The fresh source snapshot's bytes remained unchanged through the isolated startup. The installed release, its database, and desktop shortcuts were not modified.
- The focused replica-tool tests passed **3/3**.

## Release artifact

The exact-commit Windows ZIP is [YGGDRASIL-046.07a-6114e50261c0.zip](../../evidence/046-07a/YGGDRASIL-046.07a-6114e50261c0.zip).

| Property | Value |
| --- | --- |
| Source commit | `6114e50261c0c3e30919eb345a09d9f54738ab8a` |
| ZIP size | 13,882,332 bytes |
| ZIP SHA-256 | `e634e696e84eeb7e3e5190485e6eb13eb9b692ba26a2f4244722df9a152c9288` |
| Release manifest | 209 source files, with per-file byte counts and SHA-256 values |
| Package smoke | Extracted exact package started in empty World Lab mode on schema 18 and stopped cleanly; no resident or runtime database is included in the ZIP |

## Recovery procedure

This rehearsal proves the data migration and prior-runtime pair on disposable copies. Use the following procedure for a separately authorized installation window:

1. Keep the current 044 release, shortcuts, and selected database intact. Confirm the resident is paused, inference idle, and no other launch can start during the maintenance window.
2. Take a fresh consistent read-only SQLite backup of the then-current selected world. Reopen the backup and require full integrity and foreign-key checks. Record a private manifest and retain the backup outside the release directories.
3. Extract the ZIP to a new versioned release directory. Verify `release.json`, the full source commit, every packaged file digest, and the package SHA-256 above. Stage a new database copy from the fresh backup and run the schema migration and full preservation comparison before selecting the candidate.
4. Keep the 044 release and its matching schema-17 backup available. Activate the candidate only with the approved release-selection procedure and only after all staged checks pass. Verify readiness, schema 18, world lineage, resident identity, paused state, and unchanged pre-existing records.
5. For rollback, first stop the candidate cleanly and seal its current database. If it contains newer resident-authored events or other world changes, retain both databases and reconcile them; do not hide the newer data by selecting the schema-17 copy. When rollback is safe, select the retained 044 runtime with its verified schema-17 recovery copy, start it, and confirm readiness and lineage. Keep the candidate database and package until recovery is complete.

No shortcut selection, installed release replacement, production process start/stop, or live migration was performed by this qualification. Production execution remains disabled.

## Failed attempts and recovery

- The first replica command used `.\.venv\Scripts\python.exe`; PowerShell returned that the command was not recognized because this worktree has no `.venv`. No replica directory was created. Retrying with `py -3.12` succeeded.
- The first backup command invoked `tools\preserve.py` as a file and failed with `ModuleNotFoundError: No module named 'yggdrasil'`, because that invocation did not put the repository root on Python's import path. It created no snapshot. Retrying as `py -3.12 -m tools.preserve` succeeded.
- The first 044 readiness assertion expected `schema`; `/api/ready` supplies `schema_version`, so the assertion raised `Unexpected 044 schema: None`. A console break did not stop that disposable process within 20 seconds; it was terminated, confirmed absent from the listener table, and its database was reset from the verified baseline. The corrected run used `schema_version` and the local Administrator shutdown API and passed.
- Two post-run reporting snippets expected `verify()` to contain `schema_version` and `world_id`; it contains neither. The checks were corrected to use `migrations.version()` and read the stable lineage from `world_metadata`. Candidate startup and shutdown had already succeeded; the corrected full-row and lineage checks passed.
- The first available recovery checkpoint had the correct world lineage and schema but its application rows differed from the currently selected installed world. It was not used as the final qualification source. A fresh read-only backup of the current selected database was captured and the complete 044, upgrade, rollback, and repeat-upgrade sequence passed against that snapshot.
