# YGG-WORLD-LAB-RESIDENT-CONTROLS-043 qualification

**Engineering verdict: BLOCKED for owner activation.** The isolated World Laboratory implementation passed its CPU and browser checks. The owner's legacy-data reset and candidate deployment have not been authorized or performed. Unsafe clone and simultaneous multi-world execution remain unsupported.

## Source and preservation

- Branch: `codex/world-lab-resident-controls-043`; integrated source baseline: 041 line at `9325acc`, with 042's verified 100-book expansion and eight-book retirement deliberately integrated. Intermediate checkpoint: `442f0d0d8919dc26ab52247ee4f2e96124786d66`.
- No owner world database, Test Lab run, key or installed release was modified. The observed standalone Test Lab backend PID 52232 was left running. Tests used disposable databases, mock inference and installed headless Chrome with GPU disabled.
- The 100 imported books remain the local seed collection. All eight Genesis books are absent from new-world catalog and direct reading tests. No inherited resident memory or identity appears in fresh worlds.

## Implemented and verified

- Empty registry opens a World Laboratory bootstrap page, creates a confirmed first TEST or PERMANENT world, begins paused and without a resident, then resumes that selection after backend restart. Missing default or `--require-existing` data is not silently treated as an empty installation.
- Independently stored worlds, matched pair hash and isolation, startup profiles, seven cognition switches, model settings, content inventory, owner journal controls, event list, and confirmed test-world deletion use the existing World Manager. Deletion refuses the selected world, active lease, redirected path, dependent lineage and separate WATCHTOWER grant data.
- Journal writing is enforced by the action engine at 10 committed entries per rolling 60 world minutes by default for new worlds. The owner can set 0–1,000 or Unlimited. Existing worlds retain their own settings. Other legal actions remain available.
- Completed Test Lab settings can be reviewed as a new-world template. The selected world's current model and cognition settings can be exported as a validated single-arm fresh-fixture JSON configuration; standalone Test Lab imports it as an editable draft and validates it at Save. Identity, journals, memories and world database are excluded.
- A marked disposable reset helper refuses unmarked roots, redirected paths and active leases. It retains security keys and unrelated files. It was run only on a synthetic disposable tree.

## Evidence

- Full CPU suite: **277 tests, OK, 2 skipped**. Focused final checks: **8 passed**. Python compile, JavaScript syntax and `git diff --check`: passed.
- Installed Chrome on disposable backends: [World Manager screenshot](../../evidence/browser-world-lab-043-20261218205425/world-launcher-1440x900.png) and [browser report](../../evidence/browser-world-lab-043-20261218205425/browser-report.json) cover creation, matched worlds, settings, resume and confirmed test-world deletion. Screenshot SHA-256 `973714720c8e460ac20e6fbf7c1775f8bbe49080a9e49b23ce31d2f49dd9b7ff`.
- [Empty-world screenshot](../../evidence/browser-empty-world-final-20261218210423/empty-world-created.png) and [backend report](../../evidence/browser-empty-world-final-20261218210423/backend-report.json) cover first-world browser creation, no resident and graceful backend shutdown. Screenshot SHA-256 `b38f39d3cf59af922d13912314ccccc4d6f435e496c540ee1e5d605b9ddf8d3d`.
- [Test Lab exchange screenshot](../../evidence/browser-test-lab-exchange-043-20261218211053/test-lab-import.png) and [backend report](../../evidence/browser-test-lab-exchange-043-20261218211053/backend-report.json) cover an actual World Manager export imported as an editable Test Lab draft and server-validated Save. Screenshot SHA-256 `8ceeb20b9d82252befade6310b107fc19efdfda1563e467c3ebf8c8187a212c2`.
- An earlier empty-browser assertion was too broad; its local artifacts were retained but not counted. The first Test Lab import qualification attempt timed out because its harness checked an obsolete readiness field; the corrected second attempt passed. Neither incident affected owner data.

## Private owner reset scope, not executed

The fresh read-only scan covers `D:\YGGDRASIL\data`, `%LOCALAPPDATA%\YGGDRASIL` and `D:\YGGDRASIL\test-lab-owner`: **26,289 files**, **18,612,593,529 bytes**. The private per-file manifest is `evidence/private-reset-deletion-043-current-v4.json` in the isolated worktree, SHA-256 `1e5064dfc374e6a2fe89845700a5f25551697eb2bd8f572fe967f3ea176a8f73`. It proposes **1,133 legacy world/Test Lab and recovery database files**, **3,644,418,995 bytes**, spanning 19 identified world/experiment IDs; every other scanned file is explicitly retained as application, evidence, toolchain, security or browser-session data. Recovery reports, code and the verified 100-book payload remain retained. Unknown SQLite copies, including WATCHTOWER device grants, were inspected read-only and retained. The manifest has `deletion_authorized: false`; it contains private paths and is intentionally Git-ignored.

The owner must review and explicitly confirm that exact scope before any real deletion. At that time, re-scan paths and sizes, verify live services, worker leases and SQLite WAL state, then perform only the confirmed reset. PID 52232 is a running Test Lab backend and must not be stopped or treated as an experiment worker without a fresh ownership check. Legacy worlds and experiment records remain installed until a separate maintenance authorization. Historical Git evidence remains untouched.

## Remaining gates

- **BLOCKED:** actual owner-data deletion and installation cutover; neither was authorized for this engineering run. No permanent resident was awakened. No real model or GPU qualification was conducted.
- **BLOCKED:** clone with identity and event-lineage remapping, and concurrent resident simulation across worlds. One selected world at a time is supported.
- The first-world bootstrap UI provides a profile selector; detailed custom editing is available in the ordinary World Manager after creating a world. Hermes visual design is pending.
