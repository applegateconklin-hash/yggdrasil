# YGG-20261217-HARNESS-DEADLINE-009

Verdict: PASS for the CPU functional deadline guard. GPU qualification remains BLOCKED pending integrated candidate review, owner window, and resource clearance. No real Ollama process was launched.

Exact source base: 7139adfbb2809dc91db3cfc5b6aaef2178c939e0. Branch: codex/ygg-harness-deadline-009. Accepted deterministic making fixture is a separate test-only overlay, index blob 2458474c3cc3225b958fa8b01713a3b24a19894c. Historical F3 failure remains recorded; this is its narrow follow-up.

## Verified guards

The launcher requires an explicit off-on or on-off order for exactly one matched pair and logs the selected order. The mock driver uses the same pair-order parser. Cutoff parsing requires an explicit UTC clock-hour boundary in the current resource block. It rechecks available time after the primary resource probe and after preflight, conservatively reserves a 120-second restoration margin, and declines an arm with insufficient forecast time.

An independent monotonic supervisor cancels registered qualification providers at the absolute inference cutoff and terminates only its assigned child process. The request and completed-inference paths reject responses that outlive the cutoff. Partial arm results include committed database action count, trace line count, and an accounting-match flag; mismatch blocks the result. No ordinary production inference provider was changed.

CPU tests used a loopback stalled Ollama-shaped response and harmless owned/unrelated child processes. The supervisor interrupted the loopback response before its socket inactivity timeout, stopped the owned child, and left the unrelated child running until the test cleaned it up. A blocked second mock decision yielded one committed action, one trace line and no late action. Pair-order, clock-hour, post-probe margin, source-copy and prior harness regression fixtures pass.

## Results, incidents, protection

Initial focused run: 8/9, fixture assertion mistakenly counted 24 pre-existing history events. The assertion was corrected to use the sealed fixture high-water mark. Final focused run: 10/10 PASS in 8.235 s. Final full CPU suite: 133/133 PASS in 60.916 s, exit 0. `git diff --check`: PASS. Full quiet log: D:\YGGDRASIL\data\qualification\harness-deadline-009\full-cpu-tests.txt (private). No GPU, real Ollama, owner world, production service, or other project process was touched.

The guard is functional evidence only. An integrated candidate and an authorized resource window are still required before a real-model GPU trial. If a future live trial reaches its cutoff, the assignment-owned process is stopped and the partial disposable world/trace remain for sealing and review; restoration margin must be verified before any subsequent run.

Coordinator acceptance supplement: the arm now independently compares ordered `(event_id, decision_id)` pairs from the durable events table against the action trace; equal counts alone cannot pass. A direct late-completion fixture shows the qualification provider rejects an answer that finishes after its absolute cutoff. The blocked-second-decision fixture asserts one matching durable/trace decision ID and verifies no later resident event after cutoff. Final focused rerun: 11/11 PASS in 8.493 s. Final full quiet rerun: 134/134 PASS in 60.127 s, exit 0. Complete private log SHA-256 recorded in handoff.
