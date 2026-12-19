# Assignment 043 engineering checkpoint — BLOCKED

## Source authority

Authoritative integrated application baseline: `9325acc6936b26cedf8378c22a1739967915fe3c` on `codex/resident-welcome-letter-041`. Its ancestry contains WATCHTOWER Test Lab 038/038A/038B and World Manager 040. Assignment 042's `78abcec643a4431f9467bcb49200884961249a9a` is a divergent Genesis line. Its exact `vesper-library-expansion-001` manifest and text bundle were copied byte-for-byte into this isolated integration branch; the Genesis module was not merged over the current application.

## Implemented in this checkpoint

- The active built-in catalog contains the verified 100 expansion books. The retired eight Genesis IDs are not read from the active provider. Existing owner-added works remain supported by `library_works`.
- New worlds created by World Manager receive a version 1 journal policy of ten committed entries per rolling 3,600 world seconds. Existing worlds and historical qualification fixtures retain their saved policy. The action offer and execution boundary enforce the cap; duplicate decisions do not add entries.
- The selected world has an owner control for unlimited or 0–1,000 journal entries per world hour. Changes are versioned in the saved config and audited in world and manager events.
- World Manager can create TEST worlds and a two-world matched pair from one deterministic terrain seed and profile. The pair records the same canonical initial-state hash and distinct IDs and files. Creation does not start either resident.
- The existing browser World Manager shows TEST/PERMANENT classification, current journal usage, selected-world events, and an expandable book/place/object inventory. A selectable `FULL COGNITIVE WORKSPACE — FRESH START` preset preserves the seven-feature, Qwen 27B, 4096/640, 0.65, thinking-off settings.

## Verification and limits

The first integration run reported 3 failures and 18 errors. Cause classification from the raw log: one live-driver error referenced retired `book-lever`; one reading assertion assumed that the previous one-page fixture had no unread second page; the remaining 17 fixture-construction errors and two count/worker failures followed the new ten-entry cap being applied to historical raw fixtures. The fix applies the default policy only in fresh World Manager creation, and the live driver now chooses an actual catalog work. After those corrections, the CPU suite passed 268 tests with two skips. The subsequent full run with the World Laboratory changes passed 269 tests with two skips in 132.159 seconds. Focused matched-world, journal and reading tests passed (22 tests). Installed Chrome in a disposable headless backend verified the World Manager UI including the new journal control, TEST world and matched pair. Browser evidence is in `evidence/browser-world-lab-043-v7/`.

This is an intermediate candidate. It has **not** qualified an empty-registry bootstrap, deletion, simultaneous resident operation, controlled configuration differences across matched worlds, full Test Lab behavior-profile exchange, or production startup. The current server still constructs a base `Store` and calls `WorldManager.start()` before serving the world UI, so a reset to zero worlds needs an additional no-world bootstrap path. Clone remains blocked by resident identity and event-lineage safety.

## Reset boundary

The private read-only scan at `evidence/private-reset-inventory-043.json` lists 26,285 file paths and 18,612,593,525 bytes across the explicitly named `D:/YGGDRASIL/data`, `%LOCALAPPDATA%/YGGDRASIL`, and `D:/YGGDRASIL/test-lab-owner` roots. SHA-256: `38f3d9111d79b21e0fee4ed5e7a3e9e68db2938aded89240d154c4ef796850`. It is intentionally ignored by Git because it contains private local paths. It is **not** a deletion manifest: those roots include application installations, the verified 100-book recovery asset, evidence and security keys. No runtime data was deleted or copied. A Test Lab backend was observed at PID 52232; no worker was identified in the process snapshot. Its active leases and run status still require verification.

Before seeking owner confirmation, classify each candidate path by ownership and retention, record world IDs and WAL/lease state, prove a safe empty-registry bootstrap, and produce an exact deletion-only manifest. Preserve the owner identity, security keys, source, and tracked evidence. No reset or production activation is authorized by this checkpoint.
