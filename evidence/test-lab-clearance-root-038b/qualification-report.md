# Test Lab clearance root consistency — 038B

Baseline: `ce5ffe023a7330fa1e11bfca8587130b41c64afe`. Branch: `codex/watchtower-test-lab-clearance-root-038b`.

## Installed process inspection

The live standalone backend was PID 59200, Python 3.12, port 18765, launched 2026-12-18 09:44:29 Pacific. Its command line selected `%LOCALAPPDATA%\YGGDRASIL\TestLab\data\lab.sqlite3`; its working directory was this project worktree. The configured private key exists at `C:\Users\d1g1t\AppData\Local\YGGDRASIL\TestLab\data\.test-lab\clearance.key`, is 32 bytes, and was last written 2026-12-17 20:27. Key contents were not inspected. No key exists at the reported `Packages\OpenAI.Codex...\LocalCache\Local\YGGDRASIL...` path. The running backend had no child processes at inspection; no owner worker was interrupted.

The backend creates and signs receipts under `TestLab.root`, while the worker previously inferred that root from its run-folder path (`root.parent.parent`). The reported failure path corresponds to a different AppContainer `LOCALAPPDATA`. The still-running backend itself used the ordinary AppData path; worker environment inheritance at the historical failure is not recoverable from the current process. Therefore a split inherited environment is plausible but not proven as the incident's sole cause. The fix explicitly passes the backend's canonical resolved root through `YGG_TEST_LAB_ROOT`; the worker compares it to the run path's canonical root and refuses any mismatch before signature verification. No key is recreated, copied or moved.

## Changes and checks

- Backend passes `YGG_TEST_LAB_ROOT` to each worker.
- Worker validates the explicit root against its resolved run directory before loading/verifying GPU clearance.
- Missing/unreadable key errors now state the canonical key path and recovery direction; key bytes remain private.
- Receipt HMAC verification and the database's consumed single-use check are unchanged.
- Focused CPU tests: `python -m unittest tests.test_test_lab_clearance tests.test_test_lab_gpu_final tests.test_test_lab_readiness tests.test_test_lab -q` — 52 tests, one skipped, 9.658 seconds.
- Full CPU suite: `python -m unittest discover -q` — 248 tests, one skipped, 109.456 seconds.
- Existing synthetic mock signed GPU receipt completes and cannot be reused. Real GPU/model inference was not run.
- `git diff --check` passed before qualification; no production data or resident world was modified.

## Limits

The reported historical worker environment is no longer available, so this establishes and prevents backend/worker root disagreement going forward, but does not prove the exact environment split in the old failure. No isolated launcher GUI/browser check was run for 038B; the diagnostic is surfaced through worker structured errors, and the existing stale-backend version behavior remains available.
