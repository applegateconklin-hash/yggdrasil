# WATCHTOWER Test Lab readiness diagnostics — qualification report

Assignment: `WATCHTOWER-TEST-LAB-READINESS-DIAGNOSTICS-038`  
Branch: `codex/watchtower-test-lab-readiness-038`  
Requested baseline: `72e5c38a59eff5a64dfe61ef966757167944346b`  
Implementation base: `58e96d96eeabfa9ad0bebf967dc9afeacd48d683` (its merge base with the requested baseline is exactly `72e5c38a59eff5a64dfe61ef966757167944346b`).

## Disposition

**PASS for the assigned read-only readiness diagnostics, authoritative pre-readiness failure preservation, CPU regression suite, and standalone browser workflow.** No live-model, GPU, or production qualification was attempted, consistent with assignment boundaries. Readiness preview is not authorization; Start retains its source-bound checks and must revalidate.

## Implemented

- Standalone Test Lab has a read-only **Check readiness** panel with aggregate and per-check `READY`, `BLOCKED`, or `UNKNOWN`, explanations, sample times, 15-second expiry, model/profile and service state, fixture seal, host memory, worker/lease state, applicable GPU readings/process identities, and owner-window/attestation state. Mock runs identify GPU and owner checks as not applicable/unknown rather than implying real-GPU readiness.
- The dashboard uses the existing fail-closed GPU and owner-window validators. Preview neither reserves a lease, loads a model, runs inference, consumes clearance, nor writes world data. Start repeats enforcement; the displayed profile cannot prove actual installed weight digest before Start, so that remains an explicit start-time check.
- GPU diagnostic detail is restricted to local administrator access; a Watchtower phone `lab` grant receives 403 for this endpoint.
- Parent handling of a worker that exits before `worker-ready` now preserves authoritative structured worker results/status, including a specific `BLOCKED` GPU refusal and release evidence, even if `worker.log` is empty. Spawn failure, readiness timeout, process exit, and resource refusal have distinct diagnostic codes and remain represented in run history.
- Added deterministic no-socket tests for unavailable Ollama/model, busy lease, sealed fixture, 33% utilization refusal (same existing 25% limit), successful safe release reporting, stale preview, empty log with structured refusal, spawn failure, timeout, crash, and phone-grant denial.

## Verification

- Full CPU regression: `python -m unittest discover -v` — **247 tests passed, 1 skipped**, 108.574 seconds. The skipped symlink-boundary test states this Windows account cannot create a symlink; separate containment and deletion boundary tests ran.
- Focused suites after the route authorization change: `python -m unittest tests.test_watchtower tests.test_test_lab tests.test_test_lab_readiness` — **40 tests passed, 1 skipped**.
- Static checks: `git diff --check`, Python `py_compile` for changed Python modules/tests, and `node --check web/test-lab.js` — passed.
- Actual standalone backend/browser exercise: launched isolated `--test-lab-only` service on loopback with a unique temporary root and mock provider; ready endpoint returned `standalone-test-lab`; rendered the dedicated Test Lab page in a real browser without world UI; checked readiness; configured and completed a 2-arm, 2-decision mock experiment; inspected comparison/action/history/export controls; exported JSON; stopped backend from UI and confirmed its PID exited and port closed. Run ID `93267605ad72483d8602809e9f12d42d`. This is functional mock evidence, not model behavior qualification. Browser details and run receipts are retained in this directory. Screenshots were visible in the browser session but were not saved as image files.
- The reported 33% incident is reproduced by a deterministic CPU test through the same fail-closed validator; it reports utilization, available VRAM and observed GPU processes while refusing the worker. No GPU was sampled for this qualification.
- No resident world or production database was opened or changed. No inference model or GPU workload was started.

## Evidence

- `browser-acceptance.md` records the live browser workflow and backend shutdown.
- `browser-mock-run/` retains the mock comparison database, complete per-arm traces, inference records, worker records, reports and export.
- `browser/` contains the browser-downloaded JSON export and local service log.
- `sha256.json` provides SHA-256 and byte lengths for all evidence files other than the manifest itself.

## Limitations

- No actual GPU/resource telemetry, local model availability, owner attestation, or live inference was tested; those checks are unit-tested with deterministic fixtures and are revalidated on Start.
- The per-check sample expires after 15 seconds. Start never trusts a prior readiness result.
- The one skipped test requires symlink creation unavailable to the current Windows account.
- The browser run used mock inference. Its actions and metrics are not evidence of resident autonomy or behavioral efficacy.

