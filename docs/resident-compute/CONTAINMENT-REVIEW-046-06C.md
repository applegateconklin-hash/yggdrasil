# Resident computing containment review packet — 046-06C

## Review target and status

This packet prepares an **independent** containment review. It is not an approval. The current integrated application candidate read back from `codex/ygg-046-07a-unified-release` is `6114e50261c0c3e30919eb345a09d9f54738ab8a`. The 06C correction branch starts from accepted 06B `7ec4f83c1c2c909b7556e92cc0a6fa3f552af432`; its code and evidence candidate through `29418c42f1db55076f3348e0162688d8c69fb994` was independently read back from the remote. These are two separate source lines, not a merged release artifact. Before independent review, bind the packet to the final 07A release commit and the exact 06C commits selected for integration. A source revision change requires rerunning the relevant tests and reviewing its diff.

Production resident execution remains disabled. The only enabling path is a service launch with `--enable-resident-computing-lab` and a disposable TEST Ginnungagap world whose `laboratory_mode` and `computing_enabled` values are both true. The installed application and resident Vesper are outside this review fixture.

## Configuration under review

- `yggdrasil/server.py` defines `--enable-resident-computing-lab` as false by default. `ServiceComputeResources` is inert when the flag is absent and exposes `execution_default=disabled` in status. `world_manager.py` rejects `laboratory_mode` for any world whose classification is not `test`.
- A laboratory service uses one `HostAdmission` ledger with defaults of four host program slots, two per world and one per resident. Those are admission counts, not CPU shares.
- `resident_compute.runtime.Limits` defaults are 128 MiB WASM memory, 512 MiB host worker process memory, 10 billion fuel, 120 seconds cumulative active time, 3600 seconds idle and session time, 256 KiB per file, 2 MiB project storage, 8 MiB history, 64 files, 16 KiB output per operation, 64 KiB accumulated console output, two concurrent programs and one pending input per environment. The stricter per-resident service admission default of one slot applies when launched through the service.
- The exact-token context budget is available through an injected counter in `Ollama`, bound to the local model-layer SHA-256. No application service constructor injects that counter yet. Therefore the current release candidate must not claim general model-request fit or real-model qualification.
- The offline persistent tokenizer is a trusted native helper over private stdin/stdout, using the pinned `splintr==0.22.2` Rust dependency and a verified project-local vocabulary. It has not been packaged or wired into the service. A reviewer must include its executable, vocabulary digest, lifecycle and failure behavior if a later integration enables it.

## Trust boundaries

| Boundary | Trusted component | Enforcement or review question |
| --- | --- | --- |
| Owner HTTP to world runtime | Authenticated local Administrator session and private worker pipe | Confirm origin, session, controller ownership, request attribution, and that the route never accepts forged installation/resident identity. |
| Resident model action to computer | `GinnungagapComputerGatewayV1` and `ResidentComputeBridgeV1` | Confirm operation allowlist, project ownership, bounded arguments and results, revision checks, and no direct host path input. |
| Supervisor to native guest | `ExecutionAdapterV1`, `WasiRuntime`, Windows Job Object, Wasmtime quota host | Confirm per-program memory/fuel/time/output limits, process cleanup, private stage ownership and no unrestricted host Python fallback. |
| Guest to files | Custom WASI virtual filesystem and adapter SQLite store | Confirm only project files are imported, safe paths, quota before write, atomic publication, snapshot recovery, and no cross-resident data reads. |
| Guest to host services | WASI capability table | Confirm no network, printer, clipboard, process control, production database or owner credential capability is exposed. |
| Guest to world | No live `yggworld` broker | Confirm imports cannot directly mutate world databases. Future broker requests must be checked by the simulation. |
| Multiple worlds to host capacity | One service-owned `HostAdmission` ledger | Confirm lease file integrity, cross-process locking, stale incarnation recovery, and inability of guest code to change limits. Admission alone does not schedule CPU time fairly. |
| Owner gameplay to resident project | Explicit published immutable revision copied to a disposable owner environment | Confirm stdout-only player output and separation of source, private files, saves, history, and admission attribution. |

## Exact assets and dependency inventory

- CPython 3.13.15 WASI module SHA-256 `706dcc16b2eeb89628b774de9fb6841896aa11e2d20b1ec40d70e5e968a43157`; standard-library archive SHA-256 `67e1c32a85d5e0600c0939f5fd4023ca0127f1a9e81f5499697467bda67af78d`. The service verifies these before copying to its private runtime root.
- Embedded Wasmtime and `wasi-common` 46.0.3 with pinned Cargo lockfile under `resident_compute/`. The native quota host executable and serialized module are local build outputs with digest checks in `resident_compute/runtime.py` and `resident_compute/service.py`.
- Python host uses the project source; resident source runs only in CPython-WASI. `psutil==7.2.2` is benchmark-only. `gguf==0.19.0` and `splintr==0.22.2` are local 06B/06C tokenizer qualification dependencies, not part of the resident runtime.
- Upstream sources and licenses are inventoried in [046-05B qualification](QUALIFICATION-046-05B.md). Reviewer should verify final release package contents and lockfile checksums against this source revision.

## Evidence to inspect

- [ExecutionAdapterV1 contract](EXECUTION-ADAPTER-V1.md), [resident bridge contract](RESIDENT-COMPUTE-BRIDGE-V1.md), [owner HTTP contract](../design/ginnungagap/OWNER-COMPUTING-HTTP-V1.md), and [service lifecycle contract](../design/ginnungagap/SERVICE-COMPUTE-V1.md).
- [046-05B qualification](QUALIFICATION-046-05B.md): native limits, escape probes, memory/CPU samples, storage quotas and original known limitations.
- [046-06B qualification](../design/ginnungagap/QUALIFICATION-06B.md): integrated synthetic lifecycle, separate owner gameplay, 333-test suite, two real app process starts and remote readback.
- [046-06C qualification](QUALIFICATION-046-06C.md): CPU competition, actual bounded VHDX volume-full recovery, structured storage error, and tokenizer-backed serialized request measurements. An earlier 4,206-token request exceeded 4,096 context; the current synthetic request fits a provisional budget, but Ollama chat-template counting and live-model qualification remain open.

## Review decisions still required

1. Independently exercise host-file, host-network, local-service, credential and cross-world denial on disposable fixtures. Record the runtime and host OS versions and the exact source commit.
2. Rerun the extended 06C volume-full fixture, including a successful post-recovery write and revision, on a newly owner-approved attached disposable VHDX; do not reuse the detached image without owner action. Repeat on the final release artifact selected for integration. Existing evidence observed actual `ENOSPC` and `SQLITE_FULL`, preserved the last file and revision, and recovered after restart. Its immediate error is structured; the durable execution state is conservatively `service_interruption` because the full database cannot persist a specific reason.
3. Review native quota host, unsafe serialized module loading, Windows Job Object lifecycle and supervisor cancellation for guest escape or orphaned processes.
4. Review CPU scheduling fairness and resource accounting under longer concurrent CPU workloads; short 06C samples do not establish rare-stall bounds.
5. Review complete model-request budgeting and required-field retention. No live model inference is authorized in this packet.
6. Issue a signed disposition scoped to the reviewed artifact and configuration. Production activation requires a separate owner decision after that disposition.
