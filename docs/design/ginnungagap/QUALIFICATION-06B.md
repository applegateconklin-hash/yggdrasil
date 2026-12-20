# Ginnungagap integration qualification — 046-06B

Assignment `YGG-046-06B`, resident computing integration and owner gameplay.

## Source and branch

- Verified 06A source branch: `codex/ygg-046-06a-ginnungagap-foundation`.
- Verified 06A source commit and 06B starting parent: `9fc115da834c563cf5da297357ff8c9bf82adbbe`.
- 06B implementation branch: `codex/ygg-046-06b-ginnungagap-integration`.
- This implementation is a separate branch and does not modify the installed application or the 06A branch.

## Implementation

The integration uses the versioned `ResidentComputingHTTPV1` and `ServiceComputeResources` contracts documented in [OWNER-COMPUTING-HTTP-V1.md](OWNER-COMPUTING-HTTP-V1.md) and [SERVICE-COMPUTE-V1.md](SERVICE-COMPUTE-V1.md). It adds an independent Administrator page and API, preserves the existing authenticated session and CSRF boundary, and forwards world-scoped operations through the existing authenticated worker pipe.

The service installs only a verified, project-built CPython-WASI/Wasmtime runtime bundle. Both the service flag and explicit disposable world computing settings must permit execution. The normal application default creates no computing service state. No host Python fallback, GPU call, model inference, world database mutation, Vesper access or production activation is involved.

Owner gameplay requires explicit publication of a resident revision. Each game session gets a separate disposable environment and its own host admission attribution. Owner identity is taken from the authenticated Administrator session, and player sessions are bound to that identity. Player output is limited to game stdout and prompts. The player's game-authored state stays in the player environment.

## Qualification evidence

- Focused owner HTTP and service tests: 4 passed.
- Process-worker concurrent resident and owner-game qualification: passed, including interactive input, save separation, cross-owner refusal and shared admission accounting.
- Synthetic 06A end-to-end scenario, re-run on the 06B branch with the updated mock owner gateway: passed. Report and generated viewer are in `evidence/046-06b/`.
- Exact tokenizer-only measurement against the content-addressed installed `qwen3.8:27b` GGUF: passed, recorded in [model-context-tokens.json](../../../evidence/046-06b/model-context-tokens.json). The blob SHA-256 was verified, and token IDs were produced from its embedded `tokenizer.ggml.*` vocabulary using `splintr` 0.22.2. No weights were loaded for inference and no Ollama process or GPU was used.
- Actual app-process restart qualification: passed across two clean application process starts using `tools/ginnungagap/service_restart_qualification.py`. A persistent project, source and revision were recovered through the authenticated owner API with the same world and resident identities. The measured API-ready times were 0.969 s on the first process and 0.906 s after restart. Details are in [process-restart.json](../../../evidence/046-06b/process-restart.json). The run used a temporary TEST Void world, genuine CPython-WASI, no browser, Ollama, inference or GPU.
- Full repository regression suite: `python -m unittest discover -v` — 333 passed, 2 skipped in 233.343 seconds. The skipped cases report platform symlink limitations; no 06B test was skipped.
- `node --check web/resident-computing.js` and `git diff --check`: passed.

For the tokenizer probe, the initial computer-capability observation was 6,183 UTF-8 bytes and 1,576 tokens. The project-continuity observation after unrelated activity was 7,180 UTF-8 bytes and 2,098 tokens. At the supported 4,096 context and 640 output tokens, both leave space for the existing 1,024-token prompt reserve. This confirms the serialized observation payloads fit that configured budget. It does not count the system prompt, action schema or Ollama chat template, so it is not proof that every complete request fits and is not live-model qualification.

The synthetic end-to-end report separately measured 2.5 seconds cold interpreter startup, 0.0088 seconds to first interactive response and 0.1012 seconds for in-process service recovery in that run. The real app-process run measured 0.906 seconds from launch until API readiness after restart. These are single-run fixture measurements, not a concurrency capacity guarantee.

The 046-05B embedded-runtime benchmark provides ten-run distributions for this same pinned quota-host architecture: fresh Python execution median 2.576 s and p95 2.784 s; prompt readiness median 2.460 s and p95 2.645 s; input-to-first-output median 0.150 ms and p95 0.199 ms; cancellation median 74.74 ms and p95 84.57 ms. Two waiting workers used 110,182,400 bytes combined and sampled idle CPU was 0.0 seconds over 0.5 seconds. A benchmark workload with 32 execution attempts and one revision produced 21,012,057 bytes of SQLite files, which is not a steady-state storage estimate. See [046-05B qualification](../../resident-compute/QUALIFICATION-046-05B.md) and its referenced benchmark artifacts. Given the workstation's 128 GB RAM, four active program slots are a conservative lab configuration estimate, not measured four-worker capacity; CPU fairness under CPU-bound concurrency is unqualified. Keep the service admission setting configurable and do not infer GPU capacity.

## Enforcement and limits

- The WASI runtime and supervisor enforce module imports, private project preopens, memory/fuel/session/output limits, cancellation and worker resource accounting. Runtime assets and resident files are checksum verified.
- The service-level `HostAdmission` ledger enforces shared concurrent reservations with process-safe persistence and stale-incarnation recovery. It is admission accounting, not a CPU scheduler.
- Virtual project storage exhaustion, atomic file replacement, cancellation, bounded output, and stale service reservations are covered by disposable qualification fixtures. Host-wide disk-full failure during a multi-file snapshot swap and CPU scheduling fairness among CPU-bound guests remain unqualified.
- HTTP authorization and the private worker pipe enforce application identity. Projects and player sessions are separately stored and attributed.
- Qualification uses synthetic worlds, mock model providers, disposable directories and genuine CPython-WASI execution. The installed model's tokenizer was measured from its verified GGUF vocabulary without inference; live model behavior and complete chat-request token use remain unqualified. It does not prove production-grade containment against runtime or kernel vulnerabilities.
- Real world mutation, unrestricted host integrations, production activation, owner data, GPU and Vesper are outside this assignment. `yggworld` remains a future broker contract with no live mutation capability.
- This independent branch serves `/resident-computing/` without changing shared shell files. A read-only source audit verified that Codex A's integration commit `e07e7727764c5bd7b5a89a883f495eb7b2a47a99` contains this branch's implementation merge and adds the Midgard Administrator link. Its tracked 07A browser evidence includes a successful link navigation and truthful empty-computer inventory. No shared shell, WATCHTOWER or Midgard UI files were edited on this 06B branch.

## Disposition

| Area | Disposition |
| --- | --- |
| Adapter and owner API | Qualified by focused HTTP and process-worker tests |
| Genuine Python execution | Qualified using pinned CPython-WASI runtime |
| Interactive programs | Qualified with a synthetic multi-turn game and owner player session |
| Persistence and revisions | Qualified by end-to-end save, restart, recovery, compare and restore flow |
| Resource enforcement | Virtual quotas, runtime limits and cancellation qualified; measured results remain laboratory-only; host disk-full snapshot recovery and CPU fairness remain open |
| Isolation | Synthetic multi-environment and worker isolation passed; independent containment review remains outstanding |
| Multi-resident separation | Qualified for synthetic world and owner environments |
| Application integration | Included in Codex A's `e07e772` integration branch with a verified Administrator navigation link; final 07A release qualification and publication remain owned by Codex A |
| Production readiness | Not qualified or activated |

## Integration and next assignment

Run the focused suite with `python -m unittest tests.test_resident_computing_http tests.resident_compute.test_service tests.test_world_workers.ConcurrentWorldWorkerTests.test_process_workers_isolate_ginnungagap_programs_across_world_restart -v`. Run real process restart qualification with `python tools/ginnungagap/service_restart_qualification.py`; it creates and removes its own temporary TEST world. The exact model-tokenizer qualification command and local-only dependency are in `tools/ginnungagap/requirements-tokenizer.txt` and `tools/ginnungagap/model_context_qualification.py`. Enable the disposable lab only with `--enable-resident-computing-lab` and a synthetic Ginnungagap world whose computing and laboratory settings are both enabled. Never enable the option on the installed production instance.

Recommended next assignment: reconcile this separate API/page branch with Codex A's 046-02 owner navigation and authenticated WATCHTOWER management contract, followed by a dedicated independent containment review. No code has been merged into the authoritative application line.
