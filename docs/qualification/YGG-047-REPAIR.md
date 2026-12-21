# YGG-047 candidate .4 repair qualification

Overall disposable qualification verdict: **PASS**. Production activation verdict: **BLOCKED** pending the behavioral questions below. This qualification follows the [candidate .3 behavioral report](YGG-047-LIVE.md), whose reliability gate **FAIL** remains sealed.

Candidate `.4` is source `e11062441649c3b2c844b2e8d7c980f983bc1769`, packaged as `evidence/runs/YGGDRASIL-047.0-prospective-candidate.4.zip` (13,918,053 bytes, SHA-256 `6b00f4b4b6b6d3521294d396f172fc20ab14d17d2ee5828c945e17114c1acb10`). The repair shortens offer descriptions further when needed while retaining every legal offer. It also updates the durable prospective retrieval audit row when a normal retry uses the same decision ID, so a rejection followed by another attempt cannot violate the unique constraint. The earlier rejected event and exact wire requests remain available for attempt review.

The focused prospective suite passed 16 tests. A disposable copy of the exact `.3` material-failure database now produces a 5,811-byte frame containing all 40 offers under its 5,815-byte cap. A disposable copy of the retry-failure database accepted two audit writes for one decision ID and retained the latest event reference without an exception. The full suite passed 384 tests, 8 skipped, 0 failures, in 212.271 seconds. These probes establish repair of the two captured states; the live rerun tests generalization.

The new matched run uses the same eight scenarios, five trials per scenario per arm, and 200 unscripted decisions per arm with `qwen3.8:27b` and the production inference profile. It started `2026-12-21T06:52:42.348695Z` and inherits the original absolute GPU cutoff `2026-12-21T11:47:22.436297Z`. The initial source commit is recorded in its `status.json`. All trial worlds and raw requests are in ignored local `evidence/runs/ygg-047-live-04/`. No production installation, live resident database or resident computing configuration is involved.

The repaired run completed all 15 material-arrival arms, including the specific B/C trial slots that failed the `.3` byte cap. It also completed the Foundry retry-sensitive set without an audit uniqueness error. These are live-model observations under the original 4,096/640 production profile; the remaining scenarios and 200-decision arms are still running.

All **120 scenario arms** have now completed: five trials for each of eight scenarios in each of A, B and C. There were zero hard failures in this scenario phase, compared with the `.3` run's 11 observation cap errors and one audit uniqueness error. The three 200-decision unscripted arms are running; this scenario result alone is not the final readiness gate.

The unscripted A and B arms each completed 200 accepted decisions. B crossed the `.3` failure point at 160 and continued to 200 without a context-fit error under the same 4,096-token context and legal offers. C also completed 200 decisions.

## Final live result

The isolated process exited cleanly. **123/123 arms completed**, with five trials per scenario per arm and **200/200 unscripted decisions in each arm**. There were no hard arm failures. The owner primary Ollama endpoint had no model loaded after shutdown. The same installed `qwen3.8:27b` digest, context 4,096, response allowance 640, temperature 0.65, timeout 120 seconds, one retry and 11-second interval were used throughout. No recorded response reached the 640-token allowance. The repair thus passes the specific live reliability gates failed by `.3`, though this is not a full installed-release comparison.

| Unscripted measure | A: baseline mode | B: journal only | C: journal and prospective |
| --- | ---: | ---: | ---: |
| Accepted decisions | 200 | 200 | 200 |
| Mean actual prompt tokens | 2,320.120 | 2,019.545 | 2,069.957 |
| Maximum prompt tokens | 2,488 | 2,064 | 2,148 |
| Median request latency | 1.413 s | 1.284 s | 1.376 s |
| Mean response tokens | 34.385 | 28.855 | 40.817 |
| Responses at 640-token allowance | 0 | 0 | 0 |
| Distinct action kinds | 9 | 13 | 14 |
| Reading action share | 84.5% | 83.5% | 36.5% |
| Longest same-kind action streak | 24 | 26 | 11 |
| Immediate-journal exposures | 0 | 20 | 53 |
| Prospective exposures / creations | 0 / 0 | 0 / 0 | 0 / 0 |

A and B showed similarly high reading shares. C showed a different action mix, with more reflection, inspection, idle and companion interaction. C's unscripted world created and retrieved **no prospective intention**, so its action difference cannot be attributed to remembering one. The enabled instruction/schema, stochastic generation and subsequent divergent histories are plausible factors. The scenario arms recorded nine serialized prospective exposures in total and no repeated exposure within a trial. No scenario or unscripted arm created a new prospective intention from the seeded curiosity prose; no explicit revision, deferral or abandonment was observed. These zero counts describe the sampled worlds, not general rates. A resident continuing reading after a visible journal remains a valid voluntary choice. There is no evidence of an imposed action or incentive in the implementation; the observed divergence is insufficient to exclude subtler prompt effects.

## Readiness recommendation

**Engineering qualification: pass for disposable candidate `.4`. Production activation of prospective memory: defer.** The two `.3` reliability regressions did not recur in the 123-arm `.4` run, and both enabled arms reached 200 unscripted decisions. The behavioral evidence does not establish improved prospective follow through or causal benefit. The A arm uses `.4` with the feature disabled, not the installed schema-18 binary. The main stop-reading and reconsideration fixtures had gaps addressed by the supplemental comparison below. Before claiming behavioral readiness, review the large C action-distribution difference across additional unscripted seeds and compare the installed binary under a compatible matched state. Increased crafting, movement or intention completion is not a pass criterion. Keep feature activation and production execution disabled, and preserve Sable and Vesper.

A supplemental run under the same absolute cutoff addressed the two fixture gaps without changing candidate `.4` runtime code. `reading_progress` seeded a completed first reading page and a following resident journal; the first live frame offered `read_unread`. `reconsider_visible` seeded a resident-authored intention and an explicit later revision; an offline probe confirmed that C's first frame contained the revised wording with source event ID. Each supplemental scenario used five fresh matched trials per arm. **30/30 arms completed with zero hard failures.** In the reading-progress scenario, `read_unread` was selected 16/20 decisions in A, 17/20 in B and 10/20 in C; B and C had 6 and 9 immediate-journal exposures. C's reconsideration scenario had five serialized prospective exposures, one per trial, with the revised wording; no arm emitted a further structured revision. Actions after that exposure included rest, reflection, idle, inspection and reading. The resident was free to continue or change course. These observations establish availability and choice diversity, not that the memory caused a particular action.

The supplemental raw archive is `evidence/runs/YGG-047-live-04-supplemental-evidence.zip` (1,010,098 bytes, SHA-256 `cf7ec8025a4ad9904c3004418f0db4d55ff80dfcf1c25f48ca926968f9922ee5`). It contains 144 hashed evidence files plus `sha256.json`; ZIP integrity and all listed hashes passed. The harness revision was `21ee641`; candidate runtime source remained `e110624`. The private raw evidence stays local, with the sanitized hash manifest published beside this report.

## Sealed raw evidence

`evidence/runs/YGG-047-live-04-evidence.zip` is 5,022,372 bytes with SHA-256 `8d617befc831afe125436c69362737930b0bde8723dffb08fb93ef80f5707e48`. It contains 578 hashed evidence files plus `sha256.json`; ZIP integrity and every listed file hash passed. It includes all sealed seeds, three-arm cloned SQLite databases, exact model request and response metrics, action JSONL, status, analysis, model logs and source/model identifiers. Recalculate metrics with `python -m tools.analyze_047_behavior evidence/runs/ygg-047-live-04`. The earlier `.3` archive and report remain independent and unchanged.

Raw prompts and databases remain in the local private evidence archive. The sanitized hash manifest is published as [YGG-047-live-04-sha256.json](YGG-047-live-04-sha256.json) on the development branch so the local archive can be checked without publishing raw resident text. The matching `.3` hash manifest is published beside it.
