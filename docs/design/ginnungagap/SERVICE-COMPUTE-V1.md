# Ginnungagap service computing lifecycle

Contract `YGG-046-06B-SERVICE-COMPUTE-001`, version 1.

## Ownership and default state

`ServiceComputeResources` is the application process owner for one runtime installation and one host admission ledger. Its storage root is an installation-level sibling named `.resident-computing-service`; resident projects remain world-scoped under each world database directory. The application initializes the manager only after acquiring its single-process endpoint lease.

The default application launch does not create the service root, attach runtime assets, or create an admission ledger. Python execution remains unavailable. Laboratory execution requires both the explicit `--enable-resident-computing-lab` process option and a disposable Ginnungagap world configured with `laboratory_mode=true` and `computing_enabled=true`. World configuration alone cannot enable a runtime. No unrestricted host interpreter fallback exists.

## Runtime asset lifecycle

The manager accepts the pinned build output under `resident_compute/.runtime` as an input bundle. The bundle must already pass `WasiRuntime.available()`, including the pinned CPython-WASI module and archive digests and the compiled runtime digest. The service copies `python-wasi/` and `python-wasi.zip` into its private `runtime-v1` directory using a same-volume staging directory and atomic publication. A service manifest records every copied file's byte size and SHA-256. At each restart the manager verifies the inventory and rechecks runtime digests before exposing the paths to a worker. Missing or corrupted assets fail closed; the manager never downloads, rebuilds or executes them itself.

Each world worker receives only the validated asset paths and the admission-ledger settings over the existing authenticated private worker pipe. The worker constructs its own `WasiRuntime` instance, preserving per-world configured limits. Worker startup rejects malformed settings. Host execution still requires the resident world configuration's laboratory and computing flags.

## Shared admission lifecycle

All worlds and owner-player environments in one service use `.resident-computing-service/admission/host.sqlite3`. Existing `HostAdmission` OS file locking and SQLite WAL/full-sync persistence serialize reservations across primary and secondary worker processes. Host/world/resident limits remain service configuration. Runtime-incarnation heartbeats protect live slots; startup reconciliation expires stale reservations. Shutdown stops worlds and programs before the service resource manager exits. The SQLite ledger intentionally survives restart so a subsequent service can reconcile abandoned reservations rather than resetting accounting by pathname.

The ledger is accounting/admission, not CPU scheduling or an independent security boundary. Its default capacity remains conservative (4 host, 2 per world, 1 per resident); production values and cross-installation governance require separate review.

## World and player boundaries

The current simulation and process-worker adapters remain the only way to reach a world's resident computer. Caller-supplied world, resident or runtime identity fields are not accepted by resident operations. Owner-facing routes require an authenticated application Administrator session and derive owner attribution from its server-side controller identity. Public game sessions copy one explicitly published immutable revision into a different disposable environment and expose stdout only. Tracebacks, source inspection, resident project writes and resident save files are excluded from player responses. A player's game-authored saves remain inside that player's environment.

The owner page and HTTP contract are separately documented in [OWNER-COMPUTING-HTTP-V1.md](OWNER-COMPUTING-HTTP-V1.md). Codex A can add an application navigation entry through that contract without editing this subsystem's routes or presentation module.

## Qualification boundary

Service-lifecycle tests use disposable roots and the genuine pinned WASI runtime when present. They cover off-by-default behavior, atomic copy, restart reuse, manifest tamper rejection, shared worker path configuration and stale-ledger recovery. Synthetic multi-world and owner gameplay do not establish authenticated model behavior. Real inference, GPU use, Vesper, installed owner data and production activation are outside qualification. Independent containment review remains mandatory.
