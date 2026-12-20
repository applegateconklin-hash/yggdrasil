# YGG-046-05B qualification and disposition

## Source and scope

This independent hardening branch is `codex/ygg-046-05b-resident-computing`. The 046-02 parent is `639383b59543a0e009dcd7c1fe227d9757cb7358` (parent `70e9f26242319fcf99783d56c5e21f6e59b90045`); the donor is `31059e0dbaf11e751d850cbf5c1bfdf8516f5168`; their verified merge base is `ef31ab9a4c3216583e0694d63a03763987c25d3c`. `git ls-remote origin` returned those exact 046-02 and 046-05A refs. The complete 05B assignment is preserved in [ASSIGNMENT-046-05B.md](ASSIGNMENT-046-05B.md). No shared application code, production service, GPU, resident world, inference or host security setting was changed.

## Implementation

- `ResidentComputeBridgeV1` in `resident_compute/bridge.py` gives bounded structured, attributed receipts over `ExecutionAdapterV1`, persistent project/file/execution selection, expected revision checks, request replay receipts and bounded observations. The bridge contract is in [RESIDENT-COMPUTE-BRIDGE-V1.md](RESIDENT-COMPUTE-BRIDGE-V1.md).
- Resident-authored project purpose is stored as explicit factual text in bridge state; observations repeat it without inferring a goal. Project name and purpose are in the synthetic action sequence.
- `OwnerGameBridgeV1` provides mock-authorized selection and an isolated player environment. Player output filters stderr and private diagnostics; each gameplay run stages the selected revision into a different disposable environment. Tests verify the author's source hash remains unchanged.
- `HostAdmission` coordinates quotas across separately created service objects with per-resident, per-world and host limits, heartbeats, stale reservation recovery, FIFO admission tickets, configurable waits up to 30 seconds and queue cancellation. All supervisors must use the same protected ledger path; this does not connect to 046-03 or schedule CPU fairly.
- `SessionClock` separates interpreter startup, active execution, resident-inference waits, owner-interaction waits, explicit suspension and overall session lifetime. A private token marker from the trusted bootstrap starts active time immediately before resident source runs. Defaults are 120 s active, 3,600 s idle and 3,600 s total per execution. Deterministic tests advance fake clocks through 5 s, 15 s, 60 s, 5 min and 30 min waits. A real `input()` wait samples 0.0 CPU seconds across 0.5 s. A CPU-bound WASI worker is natively process-suspended and resumed; its CPU meter stops during suspension and continues afterward. An uninstrumented direct stdin read remains `running` and is stopped by the active-time limit.
- On Windows, the child starts suspended, is assigned to a kill-on-close Job Object with a process commit limit, and only then is resumed. A disposable native child attempting a 192 MiB allocation under a reduced 64 MiB job limit was terminated. Resident code did not run before assignment.
- The old Windows stage scanner and 4 KiB stress evidence remain preserved in `storage-qualification.json` and `storage-samples.json` as measurements of the 05A overshoot. The execution path now embeds Wasmtime 46.0.3 with a custom in-memory `WasiDir`/`WasiFile`; the guest receives only that virtual root, with the standard library read-only and `/sandbox/work` writable. File creation, writes, seeks that extend a file, truncation and resize check total project bytes, per-file bytes, file count and directory count under one lock before changing virtual contents. A rejected write returns genuine WASI `ENOSPC`; no disk-backed guest write can cross the in-memory quota. The test suite exercises both one-file and aggregate limits. `storage-aggregate.json` preserves the observed aggregate run; `storage-hard-boundary-qualification.json` records a 4 KiB stress run with zero observed project overshoot. A completed execution atomically replaces the private work-stage tree from the bounded VFS snapshot. Guest-created files are also atomically snapshotted on writable file close, so a closed game save survives cancellation while its program waits for input and later service restart. Snapshot staging occurs beside the project tree and is excluded from import; at most one additional project-sized snapshot can exist during that operation. The earlier periodic overshoot is no longer the enforcement mechanism.

## Demonstration and test evidence

The deterministic synthetic resident demonstration is `python -m tools.resident_compute.bridge_demo evidence/046-05b/bridge-demo.json`. It uses bridge actions for discovery, an original incrementally authored game, a genuine syntax traceback and targeted correction, a later game-loop edit, invalid and valid multi-turn play, a five-second decision delay, game save, computer/service close, unrelated synthetic-resident work, project recovery, replay, a revised rule and mock-authorized owner play. Bridge observations include a pending input prompt, recent output and last execution error. ProjectStateV1 reports source-linked revisions, attempts, save files, abandonment and voluntary reopening. The end-to-end run is genuine CPython 3.13.15 WASI under the embedded Wasmtime 46.0.3 quota host; no model or GPU was used.

The focused regression command is:

```powershell
python -m unittest discover -s tests/resident_compute -v
```

The focused command covers inherited 05A runtime behavior and the complete 05B bridge, owner, continuity, supervisor, admission and runtime qualification. Added cases verify each wait category, native process suspension/resumption, direct-stdin budget enforcement, FIFO admission and cancellation, factual ProjectStateV1 records, pending-prompt/recent-output/error observations, game save recovery, storage limits and bounded edits over code larger than the 4,096-token context. Current result: **47/47 Python tests passed in 125.174 s**; embedded Rust VFS tests: **4/4 passed**.

The accepted 046-02 integrated CPU suite passed **313 tests, 2 skipped, 190.666 s** in `evidence/046-05b/integrated-cpu-final-audit.log`. The immediately prior full run (190.731 s) is preserved as `integrated-cpu-completion.log`: it had two transient `WinError 10053` localhost fixture disconnects and one artificial absolute-deadline assertion. All three affected tests passed in isolation before the successful full rerun.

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

The ten `final-stage` lifecycle runs were collected before the custom quota host replaced the Wasmtime CLI. A final 10-sample repeat against the embedded host is in `evidence/046-05b/benchmark-final-quota-host.json`: basic execution median 3,117.50 ms, p95/max 4,952.70 ms; interactive prompt readiness median 2,634.16 ms, p95/max 3,186.64 ms; input-to-first-output median 0.150 ms, p95/max 0.238 ms; input-to-exit median 65.69 ms, p95/max 129.83 ms; cancellation median 77.43 ms, p95/max 85.678 ms. The nearest-rank p95 equals the max at ten samples. Supervisor receipt delivery distributions: input action median 1.96 ms/max 6.784 ms, completion-status action median 1.99 ms/max 2.249 ms, output action median 1.91 ms/max 3.401 ms. Startup phases separately record worker spawn, Job assignment, interpreter readiness, first output, process exit and cleanup. Idle CPU was 0.0 s over 0.5 s; sampled peak working set was 72,265,728 bytes; two waiting workers together used 110,178,304 bytes. Startup is slower than the old CLI runtime; no latency improvement is claimed. The 046-05A 4.1 s input-to-exit and 4.03 s cancellation samples remain in `evidence/046-05a/benchmark*.json`; those outliers did not recur in ten current samples. A one-off 3.26 s stage-instrumentation run remains in earlier 05B evidence. These ten samples still do not establish a rare-outlier bound.

For this 128 GB workstation, a conservative initial laboratory recommendation is at most **four active program slots**, with the existing per-runtime limit of two and a 512 MiB native commit cap per worker. This is a configuration estimate, not a measured four-worker capacity result: two waiting workers were the maximum concurrent memory sample (110,178,304 bytes total), and CPU fairness/load under concurrent CPU-bound guests remains unqualified. Keep the host-wide admission cap configurable and lower it when Vesper or other workloads need headroom. No GPU capacity is inferred from these CPU measurements.

## Runtime supply chain and limits

The runtime uses CPython 3.13.15 WASI and its standard-library archive, verified against the pinned SHA-256 values in `resident_compute/runtime.py`. The native host is built from the subsystem-specific `Cargo.toml`/`Cargo.lock` with Wasmtime and `wasi-common` 46.0.3, `sha2` 0.10.9 and exact transitive checksums. The project-local Rust toolchain is 1.100.1 for `x86_64-pc-windows-msvc`; its official rustup bootstrap SHA-256 is pinned in `build_quota_wasi_host.py`. No system PATH or system-wide package is changed. Wasmtime serializes the pinned Python module once into an ignored, host-owned `.cwasm`; the host checks its SHA-256 sidecar before unsafe deserialization. The guest cannot write the runtime asset directory. `psutil` 7.2.2 remains project-local and benchmark-only. CPython WASI assets are obtained from Brett Cannon's CPython WASI build release; the native Wasmtime dependencies are obtained from crates.io with Cargo lockfile checksums. The embedded Wasmtime crates use Apache-2.0 WITH LLVM exception; CPython standard library uses PSF-2.0; Rust and rustup are dual MIT/Apache-2.0. No network is granted to guest code.

WASI capabilities expose only the custom virtual filesystem and deny network. A Windows Job Object bounds native process memory and kills on supervisor handle loss; Wasmtime bounds guest linear memory and fuel. The supervisor limits console output and interactive wait/session time. Virtual project storage is hard-bounded before writes; atomic stage snapshots can use at most one additional configured project quota outside the import tree. Independent containment audit, failure injection for host disk exhaustion during snapshot swap, CPU scheduling fairness between multiple Wasmtime processes, scheduler integration and broad WASI escape qualification remain open. Do not treat this prototype as production-ready.

## Dispositions

| Area | Disposition |
| --- | --- |
| Adapter functionality | Pass in independent 05A and focused 05B tests, including scoped suspension and continuity contracts. |
| Genuine Python execution | Pass for the pinned CPython WASI runtime and test scope. |
| Interactive program support | Pass for stdin/stdout/stderr, distinct inference/owner waits, process suspension/resume, cancellation, long idle policy and owner mock play. |
| Persistence and revisions | Pass for SQLite-backed files, source-linked ProjectStateV1 facts, revisions, game save and restart recovery tested here. |
| Resource enforcement | Pass for laboratory CPU/fuel, idle/session, native memory, output, concurrency and virtual storage quotas; snapshot-stage disk-failure behavior still needs independent review. |
| Isolation qualification | Partial defensive qualification; not an independent security review. |
| Multi-resident separation | Pass for synthetic resident data, bridge selection and isolated execution; FIFO host admission is a prototype and requires one shared protected ledger. |
| Application integration | Not performed; explicitly outside this branch. |
| Production readiness | Not accepted. Independent containment review, disk-failure qualification and application integration remain. |

## Integration and next assignment

Use [ExecutionAdapterV1](EXECUTION-ADAPTER-V1.md) and [ResidentComputeBridgeV1](RESIDENT-COMPUTE-BRIDGE-V1.md) from an authenticated integration layer; preserve distinct owner and author identities and pass only a shared scheduler-approved runtime. A future assignment should commission an independent containment review, qualify host disk-full recovery for atomic snapshots, then integrate this versioned bridge with the then-current simulation and WATCHTOWER contracts. No application integration or activation is included here.
