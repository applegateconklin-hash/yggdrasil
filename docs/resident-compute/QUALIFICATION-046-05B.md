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
- The host storage watchdog now uses `GetFileAttributesExW` to read sizes even while WASI holds a file open. Final staged import also rechecks file size, count and total size. `evidence/046-05b/storage-qualification.json` records a live 4 KiB quota test; four observed samples range from approximately 0.2 MiB to 1.4 MiB overshoot before supervisor termination (`storage-samples.json`). These samples demonstrate the periodic scanner's behavior, not a hard maximum. The pinned CLI's documented writable `--dir` is a host-directory preopen; its I/O-size setting caps a single transfer, not cumulative writes. Its documented `WasiCtxBuilder::preopened_dir` API takes a host path and permissions, with no byte-quota parameter. A custom quota-backed WASI filesystem requires replacing or extending filesystem host calls; the Wasmtime project discussion describes that as implementing filesystem host calls rather than using its normal host-backed filesystem. This workstation has no Rust/native compiler and WSL is not installed (`storage-backend-investigation.json`). Because the assignment prohibits enabling Windows features or changing host configuration, the VM path is unavailable in this worktree. **Storage boundary remains unqualified for adversarial resident code.** A quota-enforcing filesystem broker or separately authorized VM is required before acceptance.

## Demonstration and test evidence

The deterministic synthetic resident demonstration is `python -m tools.resident_compute.bridge_demo evidence/046-05b/bridge-demo.json`. It uses only bridge actions for discovery, project and purpose, incremental source creation/edit, real syntax traceback, game inputs, a five-second decision pause while input-blocked, game save/reload after service restart, revised game rule, and mock owner play from a shared revision. It checks separate player state and unchanged resident source. It uses actual CPython 3.13.15 WASI under Wasmtime 51.0.2; no model or GPU was used.

The focused regression command is:

```powershell
python -m unittest discover -s tests/resident_compute -v
```

It covers inherited 05A runtime behavior and new bridge, identity attribution, expected-revision conflict, resident-authored purpose continuity, owner output separation, admission heartbeat and stale recovery, fake-clock waits, reduced Job Object memory enforcement, live storage stress, late-input receipt errors, bounded targeted editing of a source file larger than the 4,096-token context, and clean shutdown. The final focused suite passed **37 tests in 36.205 seconds**. During earlier host-loaded runs, two transient issues occurred: an idle-start timeout and a storage measurement above the first 1 MiB sample guard. Both caused investigation and the storage test now uses a 4 MiB *observed-sample* guard; this is not a hard bound. The affected interaction tests passed both alone and in the final suite.

The accepted 046-02 application CPU regression was run repeatedly after implementation; `evidence/046-05b/integrated-cpu-final.log` records the final run: **313 tests passed, 2 skipped, 150.408 s**. One intervening run had a transient local HTTP socket abort in `test_only_a_paired_control_grant_can_stop_and_start`; the repeat passed. An earlier successful `integrated-cpu.log` is retained. The full application suite is separate from subsystem discovery.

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

The 046-05A 4.1 s input-to-exit and 4.03 s cancellation samples remain preserved in `evidence/046-05a/benchmark*.json`; they did not recur in these ten runs. A one-off 3.26 s run during stage instrumentation also exists in the original 05B latency evidence. Measurements point to variable end-to-end worker completion/supervision scheduling, not input delivery (sub-millisecond in ten samples). The available sample does not support claiming that the rare outlier is eliminated. Idle CPU measured as 0.0 seconds for the 0.5 s wait sample. A one revision SQLite environment occupied 2,253,049 bytes; one and two waiting workers measured 87,273,472 and 96,178,176 RSS bytes in a benchmark sample. These are workstation observations, not concurrency capacity guarantees.

## Runtime supply chain and limits

The inherited bootstrap pins and hashes Wasmtime 51.0.2 Windows x64, CPython 3.13.15 WASI and the Python standard-library archive. Checksums are embedded in `resident_compute/runtime.py`; bootstrap records release source URLs, hashes and license notes in the 05A dependency inventory (`QUALIFICATION-046-05A.md`). `psutil` 7.2.2 is project-local and benchmark-only. Runtime assets are downloaded from official Wasmtime GitHub release and Python WASI build release sources, validated by SHA-256 before extraction. Runtime bundle licenses: Wasmtime Apache-2.0 WITH LLVM-exception; CPython standard library PSF-2.0. No network is granted to guest code.

WASI capabilities deny host paths outside a private stage and deny network. A Windows Job Object bounds native process memory and kills on supervisor handle loss; Wasmtime bounds guest linear memory and fuel. The supervisor limits console output and interactive wait/session time. The scanner-enforced live storage quota has observed overshoot and no strict maximum. Independent containment audit, disk exhaustion guarantees, CPU scheduling fairness between multiple Wasmtime processes, scheduler integration and broad WASI escape qualification remain open. Do not treat this prototype as production-ready.

## Dispositions

| Area | Disposition |
| --- | --- |
| Adapter functionality | Pass in independent 05A and focused 05B tests; versioned bridge is standalone. |
| Genuine Python execution | Pass for the pinned CPython WASI runtime and test scope. |
| Interactive program support | Pass for stdin/stdout/stderr, cancellation, long idle policy and owner mock play. |
| Persistence and revisions | Pass for SQLite-backed files, revisions and restart recovery tested here. |
| Resource enforcement | Partial: fuel, CPU time, idle/session, native memory, output and concurrency limits are exercised. Storage has a measured overshoot and no strict upper bound. |
| Isolation qualification | Partial defensive qualification; not an independent security review. |
| Multi-resident separation | Pass for synthetic resident data, bridge selection and isolated execution; host-wide scheduling is only admission prototype. |
| Application integration | Not performed; explicitly outside this branch. |
| Production readiness | Not accepted. Storage guarantee, independent containment review and integration qualification remain. |

## Integration and next assignment

Use [ExecutionAdapterV1](EXECUTION-ADAPTER-V1.md) and [ResidentComputeBridgeV1](RESIDENT-COMPUTE-BRIDGE-V1.md) from an authenticated integration layer; preserve distinct owner and author identities and pass only a shared scheduler-approved runtime. A future assignment should choose and qualify a hard storage boundary, commission independent containment review, then integrate this versioned bridge with the then-current simulation and WATCHTOWER contracts. No application integration or activation is included here.
