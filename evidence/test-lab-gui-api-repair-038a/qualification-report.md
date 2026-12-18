# WATCHTOWER Test Lab GUI/API repair 038A

Disposition: **PASS** for both button acceptance gates on a single disposable standalone backend, plus a live installed-backend readiness check. Baseline `c86aac6240598c4abb42f4a9e11dbfa9670a31da`; branch `codex/watchtower-test-lab-gui-api-repair-038a`.

## Incident and root cause

The installed standalone backend on `127.0.0.1:18765` was PID 9076, launched at 08:49 Pacific from this worktree before baseline commit `c86aac6` was made at 09:31. The browser served the newer `web/test-lab.js` asset (SHA-256 `8f18ffa995486142ec8adc83da2ab507c2f6582bd820ac6f6b7a9c4f51529377`) against the older Python process. Clicking **Check readiness** in the actual browser displayed `Unknown Test Lab operation.` This demonstrated a stale backend/API mismatch.

A focused HTTP regression then exposed the underlying new-code bug independently: `handle_post()` returned a deferred readiness callback, but `dispatch_current()` called `handle_post()` without returning its value. The server closed the HTTP connection without sending the callback response. This is corrected by returning the callback through the existing `dispatch()` executor, preserving the shared flow lock behavior and Origin/session checks. The explicit unknown-operation path still returns 404.

The selected historical run was displayed as `BLOCKED` in the live browser, with a measured GPU forecast timeout; it was not an active running worker. Process inspection found no `tools.test_lab_worker` process or children of PID 9076, and the existing worker lease was free. Its four run folders were observed before the graceful restart and remained present afterward. The old server was stopped through its own local shutdown control, then the actual `tools/launch_test_lab.pyw --no-open` path started PID 59200. The new backend returned `mode=standalone-test-lab`, `api_version=2` and rendered a successful readiness dashboard in a real browser. The `--no-open` test switch left the owner's browser windows alone.

The installed index database had zero `runs` rows after restart while four older run evidence folders remained. No recovery or deletion of those owner folders was attempted. Their history-index discrepancy needs separate source-of-record investigation before any reindexing; this repair preserves the files and does not claim restoration of their GUI history entries.

## Delete trace and browser acceptance

The button confirms the specific run ID, POSTs `/api/test-lab/run/{id}/delete` with the local Administrator bearer and application Origin, then refreshes history. The server checks authorization, active worker and lease, terminal state, saved-fixture references, canonical path and reparse boundaries. It renames to a quarantine folder, deletes index and clearance rows transactionally, and removes the quarantined disposable files. The browser now reports successful deletion and clears the selected run panel. Polling updates terminal history state so Delete appears without a page reload.

A separate `YGG_TEST_LAB_MOCK=1` standalone backend ran on `127.0.0.1:63091`, PID 5092, with an isolated temporary root. The browser Check readiness button showed READY on that same backend. The UI completed disposable run `c3afebe5308f46d7984e8d11d5c0111f` (two arms, two accepted decisions each), then completed dependent saved-fixture run `01bfefb1...`. Clicking the parent's Delete returned `This experiment is a saved fixture for another run; delete dependent runs first.` The parent stayed in history. Clicking the dependent run's Delete removed its history row and selected panel and displayed `Deleted experiment 01bfefb1 and its disposable evidence.` The child run folder was absent. The disposable service shut down from its UI and PID 5092 exited. This was mock inference only.

## Verification and boundaries

- Focused HTTP test: readiness POST 200 and full body, wrong Origin 403, unknown operation 404, held-lease Delete 400, stopped-run Delete 200 with removal of files and indexed history.
- Focused CPU suite: `python -m unittest tests.test_test_lab tests.test_test_lab_readiness tests.test_watchtower -v` — 42 tests, one skipped (Windows symlink creation unavailable), 9.977 seconds. Full CPU suite: `python -m unittest discover -v` — 248 tests, one skipped, 108.903 seconds. `git diff --check`, Python `py_compile` and Node syntax checks passed.
- No GPU inference, production deployment, resident-world change, forced process termination, or owner-run deletion.
- The installed standalone backend PID 59200 remains available on port 18765, with API version 2. The isolated mock backend is stopped.

Evidence files include the full CPU test log, disposable server log, and preserved mock parent run. Its child was removed through the real browser as the acceptance case. The four owner evidence folders remain outside this repository evidence directory.

