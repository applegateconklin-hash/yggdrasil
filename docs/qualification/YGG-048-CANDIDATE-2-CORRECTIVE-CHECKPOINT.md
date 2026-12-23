# YGG-048 candidate .2 corrective checkpoint after GPU loss

Status: **offline correction complete; live qualification incomplete; production NO-GO**. This checkpoint extends the [interrupted-run report](YGG-048-CANDIDATE-2-LIVE-INCIDENT.md) without changing its sealed raw ZIP, model requests, synthetic worlds, or original failure records. The WHEA warning and CUDA failure occurred close together, but their timing does not establish the initiating cause of the GPU loss.

## Completed-arm audit

The actual live-model comparison completed 15/560 planned A–H arms: all eight unscripted arms of seed zero and A–G of seed one. Each completed arm committed 100 post-seed decisions. The interrupted H arm of seed one has **21**, not 22, post-seed accepted decisions. The earlier count included a fixture-authored inhabitant event. Its 21 trace rows match the committed post-seed event IDs; its 22 wire rows include the failed HTTP 500 inference. The sealed archive and status file retain their original hashes; the public count was corrected, not the raw record.

The two unseeded associative-only arms stored five model-authored associations in total, with four later model-visible exposures. Their `reason` fields are empty, and no association was revised or released during these 200 decisions. The original wording, subject IDs, source events, decision IDs and timestamps remain in the private worlds. Some wording expresses a personal possibility; other wording is descriptive or hypothetical, and one record refers to the disposable setting. This is evidence that the capability can produce records without a seeded association, **not** proof that every record reflects durable personal significance. It also leaves false-positive attribution and later reconsideration open.

The two prospective-only arms stored four intentions. One trace shows creation, deferral, resumption, abandonment and later replacement with revised wording; the other has two creations and two abandonments. Three prospective retrievals reached the model across these two arms. Immediate-journal text was visible on 40 prospective-only requests. The available evidence supports voluntary formation and reconsideration in these traces; it does not establish long-term conditional fidelity or a target rate of intention completion.

One direct `intent_update:8` attempt in prospective-only seed one requested completion without a later observed evidence event. Server validation rejected that whole required action at event 10, then the next accepted action was different. The synthetic prospective suite already reproduces and requires rejection of unsupported completion, so the guard is operating as intended. The model-visible ordinary action form still permits an unsupported completion request; its rate and effect remain an interface limitation for the resumed comparison. This checkpoint does not relax the evidence rule or count an imagined completion.

Five optional journal-linked cognitive writes in completed candidate arms failed the resident-authored quotation rule. A read-only audit matched each rejection to a committed ordinary inhabitant event, its decision ID and action trace, and found **zero corresponding prospective or association revision rows**. Thus 5/5 ordinary actions committed while 0/5 invalid optional mutations committed. This is the intended contract: optional metadata may be refused with an explicit reason while an otherwise valid ordinary action proceeds. The direct `intent_update` above is a required ordinary action and does not fall under that contract.

Installed-source A, seed one, request 89 reached the 640-token response allowance with `done_reason=length`; its output produced one malformed-response event. Request 90 ended normally, and the arm still reached 100 accepted decisions using 101 requests. This is preserved baseline evidence, not evidence that candidate .2 truncated. Across the 13 completed candidate arms, no response reached the allowance and no observation overflow occurred. The remaining scenarios and seeds were not tested, so overflow elimination is not yet established for the full workload.

The two-seed reading shares remain provisional. Relative to candidate-disabled B, prospective-only F read 59 and 52 percentage points less in the two seeds, while instruction-only C read 21 and 50 points less. Schema-only D differed by +19 and −7 points, and associative-only G by −3 and −1. Installed A differed from B by −25 and +8. These differences and the limited memory exposures do not isolate a cognitive mechanism. No desired reading rate, attachment count, or intention-completion target is imposed.

## Restartable comparison

`tools.continue_048_live` verifies the **published SHA-256** of the raw incident ZIP, its ZIP CRC and every manifest member hash, then checks the exact candidate release package and a clean checkout at the matching source commit. It reads completed arm worlds, seeds, traces and wire from the sealed archive into a disposable verification directory. Each claimed complete arm must retain world and resident identity, expected schema, SQLite integrity and foreign keys, exactly 100 post-seed accepted events and matching trace IDs; wire requests must cover the accepted decisions. A world without a complete status record is treated as partial and must have fewer than its target decisions. Verification never changes the source archive or starts a model.

The CPU-only verification of the actual seal passed: **15 verified complete, 545 remaining, one partial H at 21/100**. The complete remaining schedule is:

| Scenario | Remaining seeds and arms | Arms |
| --- | --- | ---: |
| `unscripted` | Seed 1: H only; seeds 2, 3 and 4: A–H | 25 |
| `none`, `found_object`, `created_indifferent`, `place`, `mixed_release`, `populated`, `revisit_artifact`, `familiar_place`, `rediscovered_object`, `revised_preference`, `project_outcome`, `unfinished_return`, `neutral_control` | Each scenario: seeds 0–4, arms A–H | 520 |
| **Total** | | **545** |

The private `ygg-048-candidate2-resume-plan-01.json` enumerates every remaining tuple. Four offline continuation tests passed: complete versus partial counts, trace tampering, ZIP/member hash rejection, refusal before staging on an unhealthy GPU, and new-window cutoff/path staging with a mocked healthy device and no inference. The broader focused cognition, installed-control and continuation suite passed **39 tests**. A new-window execution creates a **new** output directory from the verified seal, records the original and new UTC cutoffs plus the resource reservation ID, rewrites copied result paths to that directory, and invokes the original source checkout's `--resume` path. Completed arms remain in the result set only after verification; the partial H world resumes from its committed post-seed events. The original archive remains immutable. No continuation was executed against the lost GPU.

The read-only optional-contract audit and full remaining-arm plan are content-hashed in the [public evidence seal](YGG-048-CANDIDATE-2-LIVE-EVIDENCE.json). The offline continuation command is:

```text
python -m tools.continue_048_live evidence/runs/ygg-048-candidate2-gpu-loss-partial-01.zip --archive-sha256 09503463d7465012b1804469d5a58e806ebdf91eb44978b39a6a022ea22aacd2 --source-checkout C:\Users\d1g1t\.codex\worktrees\ygg-048-live-648 --release-package evidence/runs/YGGDRASIL-048.0-associative-candidate.2-state.zip --release-sha256 3e526749e996cabdd30c1d7c5e326ba6e7bdd07ad3a3bd2641fc268967beafc8 --plan-output evidence/runs/ygg-048-candidate2-resume-plan-01.json
```

Do not add `--execute` until a new owner-approved window and exclusive reservation exist and the host passes independent GPU health checks. Execution additionally requires `--execute --output <new-directory> --reservation-id <calendar-event-id> --hours <authorized-duration>`. The original package source is held constant; any runtime-code correction would require a new candidate package and a fresh matched experiment, rather than combining incompatible arms.

## Acceptance criteria and blockers

Before resuming, verify the RTX 4090 is visible to `nvidia-smi` and CUDA, the installed model can load with the intended GPU placement, primary Ollama is idle, no competing reservation or compute workload exists, and a new private operations-calendar reservation leaves a cleanup margin. A reboot or driver/device reset was **not** performed in this assignment. No further GPU work is permitted while the host reports a lost device.

The resumed result must account for **560/560** A–H arms and **6,600 accepted decisions** across five seeds and fourteen scenarios, with the imported 15 arms verified and the partial H arm counted complete only after reaching 100 accepted decisions. It must report all arm failures and recovery, observation overflow, direct and optional memory rejections, actual prompt and response tokens, truncation, latency, memory creation and exposure, repeated reminders, reconsideration and release, false-positive significance, action distributions and paired reading differences. Conditional recall needs the seeded and populated-world scenarios; no inference may be drawn for them from this partial run. Ordinary actions must continue to commit when invalid optional memory metadata is rejected, while the invalid mutation remains uncommitted and explicitly recorded. Resident indifference and voluntary noncompliance remain valid outcomes.

Candidate .2 remains **NO-GO** until the complete matched run and these criteria are reviewed. Installation and resident computing require separate owner authorization. Sable, Vesper and the installed application remain untouched.
