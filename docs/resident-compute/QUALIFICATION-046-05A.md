# YGG-046-05A independent qualification

## Source and scope

This report qualifies the independent resident computing prototype on branch `codex/ygg-046-05a-python-sandbox`. The exact integrated source parent is `ef31ab9a4c3216583e0694d63a03763987c25d3c` on `codex/ygg-046-01-source-convergence`; the 046-01 tested application source is `85f429634627a1fd4535a8359a37ea89740f31c9`. The parent was verified against the remote branch before implementation. The [full assignment](ASSIGNMENT-046-05A.md) and [adapter contract](EXECUTION-ADAPTER-V1.md) are versioned with this branch.

All demonstrations used disposable synthetic environments. No existing resident, world, production service, GPU, application entry point, WATCHTOWER, World Manager, or Test Lab source was changed. The `.gitignore` change only excludes the project-local runtime cache.

## Qualification commands and evidence

Run from an isolated Windows x64 checkout after the [project-local bootstrap](README.md):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/resident_compute -v
.\.venv\Scripts\python.exe -m tools.resident_compute.demo evidence\046-05a\demo.json
.\.venv\Scripts\python.exe -m tools.resident_compute.isolation_probe evidence\046-05a\isolation.json
.\.venv\Scripts\python.exe -m tools.resident_compute.benchmark evidence\046-05a\benchmark.json
```

The recorded full suite on the final implementation and test source passed **23 tests in 31.530 seconds**. [`focused.log`](../../evidence/046-05a/focused.log) is the raw result. The suite covers real arithmetic, stdout/stderr, interpreter syntax and runtime errors, interactive input and invalid input, game victory and save/reload, cancellation, fuel timeout, memory, live and completed storage limits, output limit and pagination, project creation/edit/revision mismatch/restore, service restart, interrupted SQLite transaction recovery, two synthetic residents with concurrent sessions, attribution, corrupted project rejection, missing sandbox, and clean worker shutdown. The original game transcript is in [`demo.json`](../../evidence/046-05a/demo.json). The tests invoke the pinned WASI interpreter for resident source; they do not fabricate interpreter output. No inference was used.

The game demonstration includes an invalid command, failed crossing, lantern acquisition, successful crossing, a game-authored JSON save, service close/reopen, replay, and user cancellation. The save file represents game state; arbitrary Python heap snapshots are unsupported.

## Containment and resource results

[`isolation.json`](../../evidence/046-05a/isolation.json) records the disposable defensive probes. A guest could not see a synthetic host fixture or another environment's private file; it received no injected host environment variable. Loopback socket and host process creation raised `OSError`. Fuel exhaustion was classified `execution_timeout`; a constrained memory probe `memory_limit`; output was cut at exactly 65,536 bytes with `output_limit`; and excess project writes returned `storage_limit`. These probes establish the listed behaviors on this host and runtime version. They are not an independent sandbox security audit.

| Boundary | Enforcement and observed status |
| --- | --- |
| Host files and other environments | WASI preopens only one disposable stage; file probes denied. Private per-environment SQLite and leases; two-resident tests passed. |
| Network and host services | No WASI network/TCP/UDP/HTTP capabilities; loopback probe denied. |
| Host variables | Explicit empty guest environment; injected variable absent. |
| CPU and elapsed time | Wasmtime fuel and supervisor deadline; fuel timeout observed. Wall and idle watchdog tests passed. |
| Guest and native memory | Wasmtime 128 MiB linear-memory cap; constrained memory result observed. Windows Job Object configured for 512 MiB native commit and worker kill on handle close; **the 512 MiB native threshold was not force tripped**. |
| Storage and output | Per-file, file-count, project, history and output quotas in the supervisor; a live stage scan stops oversize work, and completed writes are rechecked before import. Storage and output results observed. |
| Cancellation | Supervisor kills the individual worker; unrelated resident worker continued in test. |

Default limits are 15 s wall time, 10 s idle input wait, 10 billion Wasmtime fuel units, 128 MiB guest linear memory, 512 MiB native worker commit, 2 MiB live project storage, 256 KiB per file, 64 files, 32 revisions/8 MiB history, 16 KiB per result, 64 KiB console total, two concurrent programs per shared runtime and one pending input. These values keep the prototype bounded on the target 128 GiB workstation while allowing the original game and small Python experiments. They are engineering laboratory settings, not production capacity commitments. Resident code cannot change them.

## Performance on the shared workstation

The benchmark makes three **fresh interpreter** executions per run. A second or third launch may benefit from OS file cache, but there is no persistent warm CPython worker. Three runs on the final code are [`benchmark-run-a.json`](../../evidence/046-05a/benchmark-run-a.json), [`benchmark-run-b.json`](../../evidence/046-05a/benchmark-run-b.json), and [`benchmark.json`](../../evidence/046-05a/benchmark.json). Two [pre-hardening](../../evidence/046-05a/benchmark-pre-hardening-a.json) [runs](../../evidence/046-05a/benchmark-pre-hardening-b.json) are retained separately and excluded from the final-code range. The last final-code run also measures the values below. Measurements include scheduling and disk contention from other active work; the outliers are preserved.

| Measurement | Observed result |
| --- | ---: |
| Fresh interpreter startup/basic execution, nine samples | 692.05–752.76 ms; median 701.51 ms |
| Initial interactive prompt readiness, last run | 645.6 ms |
| Input submission to exit across three runs | 67.82–4,099.8 ms; last run 4,099.8 ms |
| Cancellation latency across three runs | 89.35–4,031.22 ms; last run 89.35 ms |
| Idle input wait CPU, 0.5 s observation in each run | 0.0 CPU seconds sampled |
| One worker peak or sampled resident set, last run | 87,293,952 bytes |
| Two simultaneously waiting workers, combined resident set, last run | 96,276,480 bytes |
| SQLite database with two tiny files and one project revision, last run | 2,298,369 bytes |
| Service project reopen, last run | 1.52 ms |

The other two final-code runs observed one-worker sets of 87,252,992 and 87,281,664 bytes, and two-worker combined sets of 96,067,584 and 96,178,176 bytes. These figures are process samples, not peak host-wide consumption or steady-state capacity. The two-worker observation supports the configured two-program laboratory limit; it does **not** justify a larger host concurrency claim. Inactive environments require no interpreter worker and use persistent storage. No GPU capacity inference follows from these CPU measurements. Sporadic roughly four-second input-completion and cancellation delays occurred in separate runs; their cause is unresolved and should be investigated before setting an interactive latency objective.

## Dispositions

| Area | Disposition |
| --- | --- |
| Adapter functionality | **Pass for independent prototype.** Versioned, bounded, attributed actions and receipts tested. |
| Genuine Python execution | **Pass.** CPython WASI produced actual output, syntax errors, runtime exceptions and tracebacks. |
| Interactive programs | **Pass for supported `input()` programs.** Multi-turn game and cancellation tested. |
| Persistence and revisions | **Pass.** Transaction/restart/revision recovery tests passed. |
| Resource enforcement | **Pass for tested limits.** Native Job Object threshold configured but not force tripped. |
| Isolation qualification | **Pass for scoped defensive fixtures.** Independent adversarial review remains open. |
| Multiple resident separation | **Pass.** Independent names, data, histories, sessions, accounting and recovery tested. |
| Application integration | **Outside assignment; not performed.** |
| Production readiness | **Not qualified.** Authentication, preservation, scheduling and independent security review remain open. |

The assigned *independent prototype and scoped qualification* are complete. No production activation is implied.

## Limits and integration handoff

- Direct low-level stdin reads may appear `running` until input arrives; `waiting_for_input` is instrumented for Python `input()`.
- Game-authored save files are supported. Suspending and restoring arbitrary interpreter memory is unsupported.
- Import/export are bounded whole-file operations; a larger transfer needs a future chunked contract.
- The concurrency cap belongs to one shared `WasiRuntime` instance. A future application must own host-wide scheduling and select private, preserved per-world storage roots.
- Live storage scanning is periodic, so a guest can briefly overshoot its quota inside the disposable stage before termination. Completed files are quota-checked before import; a hard filesystem quota would need a stronger host facility.
- Windows Job Object assignment follows worker creation, leaving a brief pre-assignment interval for independent review. Only Windows x64 was qualified.
- The selected CPython WASI archive is a pinned third-party build. Production supply-chain and runtime security review has not occurred.
- No authenticated owner/player grant exists in this library. The integrator must keep player output separate from stderr, source and debugger observations and must map authoritative identities and runtime incarnations.
- The future `yggworld` import has no mutation implementation; any later world operation requires a simulation-owned validator and explicit grant.
- RIGR private-browser delivery could not be verified because no coordinator destination was available in the browser inventory. The versioned contract and branch are the reviewable handoff.

Implementation incidents were resolved before final testing: the initial Wasmtime timeout argument was corrected to integer milliseconds, a 2-billion-unit fuel setting was raised to 10 billion after measured game startup, and test-harness syntax/method-collision errors were fixed. A first benchmark run overlapped another workload and was discarded; subsequent runs and their outliers were retained. The next engineering assignment should be **authenticated application integration and independent containment review** against an exact reconciled source baseline, including backup/lineage and host-wide scheduler decisions. It should not activate a resident until those gates pass.
