# Genesis Internet Archive rollout

This build adds the shared Internet Archive provider and reader to the Genesis application and retains desktop protocol 1 and database schema 1. The existing shortcut, Chrome app profile, launcher configuration and Ollama endpoint can continue to be used. Online discovery begins disabled. The build does not import V1 world expansion.

## Before an owner-approved window

- Verify the current launcher target, configured world path, readiness identity and Git checkout. Confirm the source revision and release candidate, and check that unrelated owner edits remain outside the update.
- From the V1 development worktree, use `tools.preserve baseline` to take a private verified snapshot of the selected existing world. Rehearse the compatibility build against a disposable copy with cognition paused and online reading disabled.
- Review the real Archive, isolated local model and browser qualification before scheduling activation. Keep all world databases, journals and private logs local.

## Activation in the approved window

1. Pause if requested, stop through **Administrator → Stop simulation**, and verify exit and endpoint lease release. Take a fresh verified, private SQLite backup of the stopped world. Keep the installed settings and original shortcut.
2. Fast-forward the installed checkout to the exact qualified compatibility commit. Hold startup if the database path or file is missing. The launcher should point to the same existing database. The compatible tables are added transactionally with the first backend start.
3. Reopen the existing shortcut. Verify the same resident, prior local library, recent history and authored creations. Use **Administrator → Controls → Enable online discovery** when ready. The inhabitant chooses whether to use it. The owner can watch **Observer → Internet Archive** and disable online access at any time.

## Recovery

If online discovery fails, disable it and keep using the offline collection. If the build fails, stop gracefully and verify the stopped database before switching to the pre-update code. The previous Genesis code can open schema 1, including the compatible reader's extra tables, and continuing on the same file preserves newer decisions. Retain the new database and a separate verified backup whenever a restore is considered. Restoring any older copy requires owner approval and can hide newer life events.
