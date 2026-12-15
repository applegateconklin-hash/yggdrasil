# M00 preservation and M10 release procedure

Identify the original world by its verified launcher path, database and resident ID. A display name alone is insufficient because a disposable trial may use the same name. [M00 rehearsal evidence](../../../evidence/v1/M00/README.md).

## Baseline without interrupting the owner

1. Reconcile shortcut target, installation root, optional desktop configuration, actual server arguments, canonical database path and readiness world key when online. If sources disagree or the file is missing, stop the production path. Never invoke a constructor that seeds a missing world. Keep the installation checkout and files unchanged.
2. Use a separate read-only SQLite URI connection to the validated existing file with a bounded busy deadline. Capture a consistent snapshot with SQLite backup into a unique private directory under ignored local storage, outside the server’s snapshot discovery path. Allow live WAL readers. Never use a raw copy of an active main file, pretend a live DB is immutable, invoke the event-writing backup endpoint for a silent check, or force a lock. Retry later if busy.
3. Close the destination, reopen read-only and require full integrity, no foreign key failures, expected schema and coherent world JSON. Confirm the expected stable resident ID, identity and history privately. Record capture UTC, software version, source fingerprint, high-water event and snapshot digest. Keep the verified snapshot immutable by procedure. Create independent working copies from it. No inference on private copies.
4. Generate a private manifest from that same snapshot. Compare the clone to the snapshot, never to a changing live head. Check ignored paths and staged files before publication. Publish only sanitized pass/fail summaries and counts from synthetic fixtures. Never publish private manifests, file hashes, owner counts, names from private records, coordinates, messages, journals, profile data, session material or logs.

### Required preservation checks

| Domain | Compare before and after each migration and restore |
| --- | --- |
| State | Every legacy field, resident ID, name, description and source, interests, preferences, relationships, goals, projects, visitor identity, exchanges, encounters, recent readings and configuration including pause and model |
| Time and space | Tick, place, activity, start and end, path, selected resource, visitor location, all six place IDs and eleven object IDs. Preserve source values and verify a reversible spatial mapping. |
| History | Counts and ordered primary keys, original UTC and ticks, origins, kinds, details, event links, decision IDs and model tags. Compare canonical row digests and investigate any mismatch. |
| Authorship | Full text, titles, folder, shared flags, artifact IDs and update events, memories, evidence references, speakers, pending messages and reply links. Include every table and check for orphans. |

## Migration contract

- Start from SQLite `user_version=1`. Retain the six original tables and historical values. Use ordered forward-only steps with preconditions, explicit transactions, foreign keys enabled, schema ledger and version update last in the same transaction. Avoid implicit transaction boundaries. Refuse empty, corrupt, incompatible or unknown versions. Verify second execution is a no-op. Advance schema versions as capabilities land and test **all** supported starting versions to the final target.
- M00 establishes world lineage and a stable resident key derived from the existing identity, with no new awakening. Preserve the existing state as the source until each field has a single replacement owner. Use additive tables or explicit joins for ownership. M01–03 add regions, transforms, discovery, instances, paths and ecology checkpoints. M04–05 add actor-scoped observation links, memory indexes, profile versions and archive projections. M06 adds threads, delivery and deduplication. M07–09 add environment, reading progress, artifact revisions, inventory, projects, proposals and optional pet state. Device credentials and private deployment settings stay outside transferable world snapshots.
- M01 embeds the old village through a versioned transform with a tested inverse. Keep original coordinates in historical records. A Genesis moving resident already has the destination in `place`. Recover the current position by distance along the original polyline at the saved tick. Preserve timing, source, destination, remaining path and single arrival. Reserve the mapped corridor before seeding obstacles. Fail the rehearsal on an ambiguous or blocked route.
- Preserve every existing message as physical conversation. Keep the resident’s own historical interpretations labeled as such. Backfill history only from reliable source records. Mark missing historical versions unavailable and keep ambiguous source text intact. New profile changes and document revisions append complete versions with evidence. Never fabricate lost drafts or unseen observations.
- Test fresh creation explicitly on isolated fixtures. Reject accidental creation on a configured populated installation. Refuse mismatched snapshot lineage, unsupported versions or an unverified migration. Give an actionable diagnostic without changing the source. Retain a documented path to import verified legacy snapshots through staging.
- Exercise interrupted writes, lock contention, insufficient storage, malformed JSON, broken links, wrong-world snapshots, interrupted cutover, restore and restart on disposable copies. Re-run the manifest and rollback suite after every schema change. Compare before starting a backend, since normal startup records a system event and resets visitor presence.

## Maintenance and rollback

**Requires an explicit owner window.** Development qualification never grants permission to stop, restart, replace, upgrade or restore a running owner world.

1. Confirm release and recovery revisions, deployment paths, free space, known-good launcher and rollback media. Record the intended switch and pre-stop state privately. Prevent new launches during the window. Drain decisions, use graceful shutdown and verify process exit and lease release. If the owner world has changed since rehearsal, the fresh state takes precedence.
2. Re-identify the stopped source. Take a fresh verified SQLite backup and manifest. Preserve the original database directory, matching runtime, shortcut target and configuration. Migrate a new staged database from that backup, under exclusive maintenance control. Repeat every check. Any mismatch cancels the switch.
3. Use versioned deployment directories and one atomic activation pointer or equivalent atomic launcher selection. Keep the previous deployment intact. Resolve the selected runtime, schema and database together. Journal the transition locally. On interruption, refuse ambiguous pairs and keep both sets for recovery. Never mix SQLite WAL or shared-memory files across versions.
4. Verify readiness in a maintenance state with cognition held, no new identity and no private content in logs. Check the actual shortcut, resident ID, location and archive, then restore the owner’s intended operating state. Record the deployed hashes and outcome privately.
5. On a failed preflight, keep using the intact old pair. After cutover, stop only within authority and take a verified rescue snapshot of the new state. If no new meaningful records exist, select the previous pair and confirm manifest, readiness and restart. If newer life events exist, preserve both worlds and obtain an explicit reconciliation decision before a rollback that would hide them. Never silently discard time or attempt an in-place downgrade.

Before release, prove this whole procedure in two disposable deployments including a forced interruption and a changed post-switch world. Test a restore from backup into an empty staging directory as well as a pointer reversal. Record recovery duration, last durable event, any lost uncommitted work and checks. Keep the owner backup private and available beyond the upgrade.


## Available staging commands

Run in the development checkout. Use a new ignored private directory for each result. These operations leave the selected source unchanged.

```powershell
python -m tools.preserve baseline <validated-source-db> evidence/runs/private/baseline --resident Vesper
python -m tools.preserve upgrade evidence/runs/private/baseline/world.sqlite3 evidence/runs/private/candidate
python -m tools.preserve rollback evidence/runs/private/baseline/world.sqlite3 evidence/runs/private/recovered
```

Treat a directory without a completed manifest as an incomplete operation. Retain failed outputs locally for diagnosis. Completed backups are standalone SQLite files. The manifest fingerprints all existing application rows, including Archive books, cached passages, bookmarks and reading notes.

### Select or recover a Windows release

Use this tool during the approved maintenance window after making the fresh backup. Create a second Windows shortcut pointing to the staged runtime's `Launch-Yggdrasil.pyw` and its own configuration and database. Use the current application and Ollama ports. Pause the source world, end the active visitor session, let pending Archive requests finish and verify both backends are stopped. Keep the original runtime and database in place. Use a new private journal directory outside either runtime.

```powershell
python -m tools.release_switch prepare <private-journal-directory> <current-shortcut.lnk> <staged-shortcut.lnk>
python -m tools.release_switch status <private-journal-directory>
python -m tools.release_switch activate <private-journal-directory>
```

These commands leave start and shutdown under Administrator control. Open the selected shortcut and verify readiness, lineage and preservation while paused. If selection is interrupted, inspect `status`, stop the selected backend within the maintenance window and run `recover`. For a deliberate reversal, stop both backends and run `rollback`. If either release contains newer world records, keep both pairs and use the owner reconciliation procedure above. [Windows cutover qualification](../../../evidence/v1/M10/release-cutover.md).


## Worlds and checkpoint selection

World Manager Amendment 002 adds a local registry for independent named worlds and named checkpoints. Registry metadata records the expected world identity and verified selection. Stage a candidate off the selected path, verify it, and keep the previous selection and recoverable database until activation succeeds. When a switch requires closing an active scheduler, stop it durably before opening its replacement. Recover the verified previous selection after a failed cutover. A fresh start is a new lineage and an archive of the former world. A checkpoint restore remains on the same lineage and preserves a verified pre-restore state. Rehearse all operations on disposable data before offering a production maintenance window.
