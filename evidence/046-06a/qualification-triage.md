# YGG-046-06A engineering qualification notes

Synthetic fixture root: a unique `TemporaryDirectory` per case. No owner world, existing resident world, production service, GPU or model inference was used.

## Preserved issues and correction evidence

- An early migration-fixture run failed because the downgrade helper removed schema 15/16 records but left the new schema 18 `world_definition` row. The fixture was corrected to remove schema 18 metadata and ledger entries before migration. The corrected world manager and welcome tests pass and verify schema 18 migration without rewriting legacy world state.
- The first integrated polling helper reused one `ExecutionAdapterV1` request ID. The idempotent receipt correctly replayed the first `running` observation, which made the fixture wait to its deadline. Polls now use a new request ID per observation. Genuine syntax-error, runtime-error and corrected execution tests pass.
- A first computer-file test supplied the unsupported key `body`; the bridge contract requires `text`. The adapter correctly created an empty file, so that attempt is not counted as Python evidence. The corrected `text` operation ran genuine CPython-WASI and returned actual `stdout`.
- Service restart initially derived a different computing environment ID because the creation request ID changed with runtime incarnation. The environment now has a stable creation request and non-incarnated creation receipt; program calls still carry the active runtime incarnation. A readback check confirmed the environment ID and active project recover while the runtime incarnation changes.
- Dynamic Ginnungagap movement initially exposed Midgard assumptions in route and nearby-object helpers. Those helpers were switched to the versioned world definition. Focused and full world suites exercise the unchanged Midgard path and the new Ginnungagap presets.
- Snapshot publication is qualified with a SQLite trigger that injects a bounded `synthetic disk full` failure on new file insertion. The replacement runs inside a savepoint, reports `snapshot_failure`, preserves the previous valid file hash and passes `PRAGMA integrity_check`. This does not simulate an actually exhausted host volume.

## Pinned runtime acquisition

The project-local bootstrap verified the CPython 3.13.15 WASI archive against the source-pinned SHA-256 and compiled the embedded Wasmtime 46.0.3 quota host with project-local Rust 1.100.1. Assets remain in ignored `resident_compute/.runtime/`; no system package or Windows feature was installed. The available check validates CPython WASM/archive, compiled host and compiled-module hashes before a program can start.

## End-to-end demonstration

Run `python -m tools.ginnungagap.demo evidence/046-06a/end-to-end.json`. The deterministic fixture uses the simulation action engine and genuine CPython-WASI. It writes and repairs source, plays an original interactive game, handles invalid input, preserves a game-authored save through 100 unrelated resident actions and service restart, records a second source revision, publishes an immutable revision to the mock owner contract, and runs that revision in a separate disposable owner environment with separate save state. `end-to-end.json` contains the factual run and resource measurements; the companion `end-to-end.html` is an offline debug view of the versioned world, resident location, computer, project, runtime and correspondence state.

All measurements and qualification remain laboratory evidence. They are not an independent containment audit or production-readiness claim.
