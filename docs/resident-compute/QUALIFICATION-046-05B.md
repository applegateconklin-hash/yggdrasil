# YGG-046-05B qualification and disposition

## Source and scope

This independent hardening branch is `codex/ygg-046-05b-resident-computing`. The 046-02 parent is `639383b59543a0e009dcd7c1fe227d9757cb7358` (parent `70e9f26242319fcf99783d56c5e21f6e59b90045`); the donor is `31059e0dbaf11e751d850cbf5c1bfdf8516f5168`; their verified merge base is `ef31ab9a4c3216583e0694d63a03763987c25d3c`. `git ls-remote origin` returned those exact 046-02 and 046-05A refs. The complete 05B assignment is preserved in [ASSIGNMENT-046-05B.md](ASSIGNMENT-046-05B.md). No shared application code, production service, GPU, resident world, inference or host security setting was changed.

## Implementation

- `ResidentComputeBridgeV1` in `resident_compute/bridge.py` gives bounded structured, attributed receipts over `ExecutionAdapterV1`, persistent project/file/execution selection, expected revision checks, request replay receipts and bounded observations. The bridge contract is in [RESIDENT-COMPUTE-BRIDGE-V1.md](RESIDENT-COMPUTE-BRIDGE-V1.md).
- Resident-authored project purpose is stored as explicit factual text in bridge state; observations repeat it without inferring a goal. Project name and purpose are in the synthetic action sequence.
- `OwnerGameBridgeV1` provides mock-authorized selection and an isolated player environment. Player output filters stderr and private diagnostics; each gameplay run stages the selected revision into a different disposable environment. Tests verify the author's source hash remains unchanged.
- `HostAdmission` coordinates quotas across separately created service objects with SQLite leases, per-owner limits, host limits, heartbeats, stale reservation recovery and cancellation. It can later be adapted to the shared scheduler contract; it does not connect to 046-03.
- `SessionClock` separates interpreter startup, active execution, input idle and overall session lifetime. A private token marker from the trusted bootstrap starts the active clock immediately before resident source is run. Defaults are 120 s active, 3,600 s idle and 3,600 s total per execution. Tests advance deterministic fake clocks through 5 s, 15 s, 60 s, 5 min and 30 min waits; a bounded real test confirms an idle WASI worker consumes 0.0 sampled CPU seconds over 0.5 s and is stopped at its idle deadline. Wasmtime fuel remains enabled across waits.
- On Windows, the child starts suspended, is assigned to a kill-on-close Job Object with a process commit limit, and only then is resumed. A disposable native child attempting a 192 MiB allocation under a reduced 64 MiB job limit was terminated. Resident code did not run before assignment.
- The old Windows stage scanner and 4 KiB stress evidence remain preserved in `storage-qualification.json` and `storage-samples.json` as measurements of the 05A overshoot. The execution path now embeds Wasmtime 46.0.3 with a custom in-memory `WasiDir`/`WasiFile`; the guest receives only that virtual root, with the standard library read-only and `/sandbox/work` writable. File creation, writes, seeks that extend a file, truncation and resize check total project bytes, per-file bytes, file count and directory count under one lock before changing virtual contents. A rejected write returns genuine WASI `ENOSPC`; no disk-backed guest write can cross the in-memory quota. The test suite exercises both one-file and aggregate limits. `storage-aggregate.json` preserves the observed aggregate run; `storage-hard-boundary-qualification.json` records a 4 KiB stress run with zero observed project overshoot. A completed execution atomically replaces the private work-stage tree from the bounded VFS snapshot. Guest-created files are also atomically snapshotted on writable file close, so a closed game save survives cancellation while its program waits for input and later service restart. Snapshot staging occurs beside the project tree and is excluded from import; at most one additional project-sized snapshot can exist during that operation. The earlier periodic overshoot is no longer the enforcement mechanism.

## Demonstration and test evidence

The deterministic synthetic resident demonstration is `python -m tools.resident_compute.bridge_demo evidence/046-05b/bridge-demo.json`. It uses only bridge actions for discovery, project and purpose, incremental source creation/edit, real syntax traceback, game inputs, a five-second decision pause while input-blocked, game save/reload after service restart, revised game rule, and mock owner play from a shared revision. It checks separate player state and unchanged resident source. It uses actual CPython 3.13.15 WASI under the embedded Wasmtime 46.0.3 quota host; no model or GPU was used.

The focused regression command is:

```powershell
python -m unittest discover -s tests/resident_compute -v
```

It covers inherited 05A runtime behavior and new bridge, identity attribution, expected-revision conflict, resident-authored purpose continuity, owner output separation, admission heartbeat and stale recovery, fake-clock waits, reduced Job Object memory enforcement, live and aggregate storage limits, closed-save recovery after worker interruption and service restart, late-input receipt errors, bounded targeted editing of a source file larger than the 4,096-token context, and clean shutdown. Final requalification on the current source passed: focused Python suite **39/39 passed, 93.882 s** (no skips); embedded Rust VFS tests **4/4 passed**.

The accepted 046-02 application CPU regression was run repeatedly after implementation; `evidence/046-05b/integrated-cpu-requalification.log` records this branch requalification: **313 tests passed, 2 skipped, 142.252 s**. Earlier successful and transient-failure logs remain retained. The full application suite is separate from subsystem discovery.

## Latency investigation

Ten instrumented fresh-interpreter runs are preserved in `evidence/046-05b/latency/final-stage-1.json` through `final-stage-10.json`. Stage stamps separate launch request, worker spawn, Job assignment, prompt output, input delivery, first output, process exit and cleanup. Summary across these ten runs:

| Measurement | Median | p95 | Maximum |
| --- | ---: | ---: | ---: |
| Fresh execution | 715.49 ms | 765.05 ms | 765.05 ms |
| First interactive prompt | 663.51 ms | 705.88 ms | 705.88 ms |
| Input to first output | 0.153 ms | 0.388 ms | 0.388 ms |
| Input to exit | 64.38 ms | 1,124.7 ms | 1,124.7 ms |
| Cancellation | 75.86 ms | 84.48 ms | 84.48 ms |
| Native spawn | 7.204 ms | 9.984 ms | 9.984 ms |

Those ten lifecycle-stage runs were collected before the custom quota host replaced the Wasmtime CLI. A fresh repeat against the final embedded quota host is recorded in `evidence/046-05b/benchmark-final-quota-host.json`: ten basic executions measured median 2,619.15 ms, nearest-rank p95 3,444.73 ms and maximum 3,444.73 ms; prompt readiness was 2,538.02 ms in the interactive sample; input-to-first-output was 0.158 ms; input-to-exit was 72.08 ms; cancellation was 66.18 ms; idle CPU was 0.0 s over 0.5 s; sampled peak working set was 72,261,632 bytes. The current embedded host has higher interpreter startup latency than the earlier 51.0.2 CLI path. These ten basic runs do not support p95/max claims for input or cancellation. The 046-05A 4.1 s input-to-exit and 4.03 s cancellation samples remain preserved in `evidence/046-05a/benchmark*.json`; they did not recur in these ten runs. A one-off 3.26 s run during stage instrumentation also exists in the original 05B latency evidence. Measurements point to variable end-to-end worker completion/supervision scheduling, not input delivery (sub-millisecond in ten samples). The available sample does not support claiming that the rare outlier is eliminated. Idle CPU measured as 0.0 seconds for the 0.5 s wait sample. A one revision SQLite environment occupied 2,253,049 bytes; one and two waiting workers measured 87,273,472 and 96,178,176 RSS bytes in a benchmark sample. These are workstation observations, not concurrency capacity guarantees.

## Runtime supply chain and limits

The runtime uses CPython 3.13.15 WASI and its standard-library archive, verified against the pinned SHA-256 values in `resident_compute/runtime.py`. The native host is built from the subsystem-specific `Cargo.toml`/`Cargo.lock` with Wasmtime and `wasi-common` 46.0.3, `sha2` 0.10.9 and exact transitive checksums. The project-local Rust toolchain is 1.100.1 for `x86_64-pc-windows-msvc`; its official rustup bootstrap SHA-256 is pinned in `build_quota_wasi_host.py`. No system PATH or system-wide package is changed. Wasmtime serializes the pinned Python module once into an ignored, host-owned `.cwasm`; the host checks its SHA-256 sidecar before unsafe deserialization. The guest cannot write the runtime asset directory. `psutil` 7.2.2 remains project-local and benchmark-only. CPython WASI assets are obtained from Brett Cannon's CPython WASI build release; the native Wasmtime dependencies are obtained from crates.io with Cargo lockfile checksums. The embedded Wasmtime crates use Apache-2.0 WITH LLVM exception; CPython standard library uses PSF-2.0; Rust and rustup are dual MIT/Apache-2.0. No network is granted to guest code.

WASI capabilities expose only the custom virtual filesystem and deny network. A Windows Job Object bounds native process memory and kills on supervisor handle loss; Wasmtime bounds guest linear memory and fuel. The supervisor limits console output and interactive wait/session time. Virtual project storage is hard-bounded before writes; atomic stage snapshots can use at most one additional configured project quota outside the import tree. Independent containment audit, failure injection for host disk exhaustion during snapshot swap, CPU scheduling fairness between multiple Wasmtime processes, scheduler integration and broad WASI escape qualification remain open. Do not treat this prototype as production-ready.

## Dispositions

| Area | Disposition |
| --- | --- |
| Adapter functionality | Pass in independent 05A and focused 05B tests; versioned bridge is standalone. |
| Genuine Python execution | Pass for the pinned CPython WASI runtime and test scope. |
| Interactive program support | Pass for stdin/stdout/stderr, cancellation, long idle policy and owner mock play. |
| Persistence and revisions | Pass for SQLite-backed files, revisions and restart recovery tested here. |
| Resource enforcement | Pass for laboratory CPU/fuel, idle/session, native memory, output, concurrency and virtual storage quotas; snapshot-stage disk-failure behavior still needs independent review. |
| Isolation qualification | Partial defensive qualification; not an independent security review. |
| Multi-resident separation | Pass for synthetic resident data, bridge selection and isolated execution; host-wide scheduling is only admission prototype. |
| Application integration | Not performed; explicitly outside this branch. |
| Production readiness | Not accepted. Independent containment review, disk-failure qualification and application integration remain. |

## Integration and next assignment

Use [ExecutionAdapterV1](EXECUTION-ADAPTER-V1.md) and [ResidentComputeBridgeV1](RESIDENT-COMPUTE-BRIDGE-V1.md) from an authenticated integration layer; preserve distinct owner and author identities and pass only a shared scheduler-approved runtime. A future assignment should commission an independent containment review, qualify host disk-full recovery for atomic snapshots, then integrate this versioned bridge with the then-current simulation and WATCHTOWER contracts. No application integration or activation is included here.
