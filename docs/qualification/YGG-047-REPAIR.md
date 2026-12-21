# YGG-047 candidate .4 repair qualification

Status: **running**. This qualification follows the [candidate .3 behavioral report](YGG-047-LIVE.md), which remains sealed and concluded **not production ready**.

Candidate `.4` is source `e11062441649c3b2c844b2e8d7c980f983bc1769`, packaged as `evidence/runs/YGGDRASIL-047.0-prospective-candidate.4.zip` (13,918,053 bytes, SHA-256 `6b00f4b4b6b6d3521294d396f172fc20ab14d17d2ee5828c945e17114c1acb10`). The repair shortens offer descriptions further when needed while retaining every legal offer. It also updates the durable prospective retrieval audit row when a normal retry uses the same decision ID, so a rejection followed by another attempt cannot violate the unique constraint. The earlier rejected event and exact wire requests remain available for attempt review.

The focused prospective suite passed 16 tests. A disposable copy of the exact `.3` material-failure database now produces a 5,811-byte frame containing all 40 offers under its 5,815-byte cap. A disposable copy of the retry-failure database accepted two audit writes for one decision ID and retained the latest event reference without an exception. The full suite passed 384 tests, 8 skipped, 0 failures, in 212.271 seconds. These probes establish repair of the two captured states; the live rerun tests generalization.

The new matched run uses the same eight scenarios, five trials per scenario per arm, and 200 unscripted decisions per arm with `qwen3.8:27b` and the production inference profile. It started `2026-12-21T06:52:42.348695Z` and inherits the original absolute GPU cutoff `2026-12-21T11:47:22.436297Z`. The initial source commit is recorded in its `status.json`. All trial worlds and raw requests are in ignored local `evidence/runs/ygg-047-live-04/`. No production installation, live resident database or resident computing configuration is involved.

The repaired run completed all 15 material-arrival arms, including the specific B/C trial slots that failed the `.3` byte cap. It also completed the Foundry retry-sensitive set without an audit uniqueness error. These are live-model observations under the original 4,096/640 production profile; the remaining scenarios and 200-decision arms are still running.

All **120 scenario arms** have now completed: five trials for each of eight scenarios in each of A, B and C. There were zero hard failures in this scenario phase, compared with the `.3` run's 11 observation cap errors and one audit uniqueness error. The three 200-decision unscripted arms are running; this scenario result alone is not the final readiness gate.

The unscripted A and B arms each completed 200 accepted decisions. B crossed the `.3` failure point at 160 and continued to 200 without a context-fit error under the same 4,096-token context and legal offers. The C arm is running; final metrics and recommendation await its checkpoint.
