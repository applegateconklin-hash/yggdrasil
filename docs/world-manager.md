# World Manager

Open **Administrator → World Manager** in the local Windows application.

- **Restart simulation** stops the active scheduler and reopens the selected database. The window reconnects in place and loads the current map. The resident, clock, saved settings and authored history carry forward.
- **Save checkpoint** names and verifies a consistent SQLite copy. **Restore checkpoint** shows the saved resident and date, asks for confirmation and creates a verified checkpoint of the state immediately before restoring.
- **Create another world** saves an independent world without selecting it. Choose a generated seed, reuse the current seed, or enter a number from 0 to 4,294,967,295. Each new resident chooses a fresh identity.
- **Start fresh and archive current world** uses the selected seed policy, asks for confirmation, keeps the previous database available and starts a new awakening. **Switch** reopens any available saved or archived world. Only one world runs at a time.

The Windows shortcut continues to use the configured base deployment. The local registry under that deployment’s private `.world-manager` directory records the verified selected ID, named checkpoints and administration history. A selection is durable across shutdown and reopening. Switching verifies the destination before enabling its scheduler, and a failed startup reopens the previous verified world when storage remains available. A missing or unreadable database needs repair through the verified backups. Keep the base database, registry, managed directories and backups together.

Checkpoint rollback is confined to the current world lineage. A fresh start creates a distinct database and never reuses the previous resident’s identity or history. Remote mobile and Visitor sessions have no lifecycle permissions. The original owner deployment should be replaced only in a separately authorized maintenance window.

`python -m tools.world_manager_qualify evidence/runs/private/world-manager` drives these flows in installed headless Windows Chrome against a disposable world.
