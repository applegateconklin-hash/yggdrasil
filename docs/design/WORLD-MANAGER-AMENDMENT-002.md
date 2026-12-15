# World Manager — Owner-controlled reset and world selection

Authority: owner request for a simulation reset capability, 14 December 2026. Add to the active YGGDRASIL-V1-FOUNDATIONS plan. This is design authority only; it does not authorize resetting, stopping, migrating or replacing the live owner world now. It supplements the existing preservation requirements and does not weaken them.

## Owner-facing Administrator controls

Implement a clear World Manager with:

- Restart simulation: safely restart the selected backend using the same persistent world, identity, settings and history.
- Save checkpoint: create a named, consistent, verified SQLite snapshot of the selected world.
- Restore checkpoint: select a compatible checkpoint of the same world lineage, preview its date and identity, confirm the rollback, and preserve a verified pre-restore checkpoint.
- Start fresh: deliberately begin a new world and awakening, with a choice to reuse the current terrain seed or generate/select a new seed. Automatically archive the prior complete world with its identity, memories, writings, artifacts, correspondence, configuration, terrain and history intact. Never overwrite or purge the old world.
- Create another world: create a separate named persistent world without overwriting the current one. It must have its own unique world ID, lineage, storage and fresh independent awakening; no inherited memories unless a separately specified and authorized import feature is used.
- Switch worlds: list saved/archived worlds with owner-selected labels, resident name when available, last activity, creation date and selected-world status. Reopen the selected world without replacing its resident. Initially only one active simulation/model scheduler at a time; stop the old backend cleanly and verify the selected identity before enabling new inference.

Distinguish software restart, checkpoint rollback and a fresh awakening in labels, confirmation dialogs and resulting state. Fresh awakening and rollback require explicit administrator confirmation. Do not require a reason for experimenting. Never let an inhabitant or ordinary visitor invoke these administrative operations. Restrict remote use under existing authentication/authorization rules; local administrator operation is sufficient as a starting surface if remote administrative control is not approved.

## Preservation and lifecycle

Use the existing migration, backup and recovery infrastructure. Validate database integrity, world identity and lineage before a switch or restore. Use atomic selection/activation and failure recovery; failed creation or launch must leave the original world recoverable and selected if cutover has not succeeded. Keep existing desktop shortcut and browser reconnection functioning against the selected verified world. Distinguish missing/corrupt data from an intentional new-world operation: never silently create a new world in place of missing owner data. Keep private data and saved worlds local and excluded from public evidence. No automatic permanent deletion, no multi-model contention, no unnecessary new dependencies.

The existing Vesper world remains the default unless the owner explicitly chooses another world. Preserve Vesper through development and migration. A new inhabitant must choose its own identity; do not hardcode the name Vesper or force personality traits. Do not alter any production world for acceptance testing.

## Acceptance

Use isolated disposable worlds to verify restart preserves identity and contents; named checkpoints and compatible restore work; incompatible lineage is rejected; Start fresh archives the old world and produces an independent awakening using the selected terrain seed; new-world creation does not alter prior worlds; switching returns to the exact existing identity and history; only one scheduler runs; selected-world state survives restart; failure during cutover recovers safely; ordinary visitors and model actions cannot reset or select worlds. Verify actual desktop UI and shortcut operation, and carry applicable tests into final M10 qualification. Record real evidence without publishing owner journals or databases.

Integrate into the durable V1 requirements, plan and acceptance register under M00/M10 (with M05 administrator UI integration as appropriate). Preserve the active goal, milestone order and maintenance authorization. Do not interrupt ongoing implementation merely to implement this amendment immediately.
