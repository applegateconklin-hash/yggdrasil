# YGG-20261217-ARCHIVE-CLOCK-DESIGN-011

**Status:** design only. No receipt scheduler, world migration, live Archive call, or behavioral qualification is included. Exact source base: `ca70e8bdd2f8e003a706a71dfdf340201dd5d8a4`. The persisted manual-receipt gate in `docs/qualification/YGG-20261217-ARCHIVE-RECEIPT-004.md` passed; accelerated asynchronous parity remains **BLOCKED**.

## Current contracts and the missing clock

| Source | Observed contract |
| --- | --- |
| `yggdrasil/research.py:40-46,116,326-330` | An outbound resident action and one queued `ia_jobs` row commit together; a partial unique index permits one queued/running job. |
| `yggdrasil/research.py:405-430` | The worker checks Archive enablement and retry time, atomically claims a due queued row as running and increments `attempts`, then fetches outside the transaction. |
| `yggdrasil/research.py:456-524` | `accept`/`reject` change only an active running job. Success writes one system `archive_result` and completes the job; a final failure writes `archive_unavailable`. Temporary failure requeues with backoff. Disabled/cancelled jobs ignore late results. |
| `yggdrasil/research.py:139-150` | Restart changes running jobs back to queued. A held `Research` has no worker thread. |
| `yggdrasil/simulation.py:427-480` | Controlled time advances through ecology and movement boundaries, then prepares one decision. |
| `tools/mimir_accelerated.py:26-84` | The driver serializes decisions and advances activity without wall sleep. It deliberately raises after an outbound Archive action because no timed receipt driver exists. |
| `tests/test_archive_receipts.py` | Network-free tests prove manual claim/accept/reject persistence, duplicate suppression, cancellation, restart requeue, and equivalence of persisted worker/manual results. They do **not** prove timed parity. |

`Research.clock` also supplies UTC cache and daily-byte dates. A future disposable adapter must map a pinned UTC epoch plus virtual elapsed seconds into that clock; passing virtual time zero as real UTC would make cache and quota dates misleading. The simulation clock remains the separate monotonic `VirtualClock`.

## Recommended minimal controlled adapter

Keep one ordinary `Simulation` decision call and the existing `Research.accept`/`reject` persistence path. In a disposable, `controlled=True` world, construct held `Research` with a network-denying deterministic mock source. Add an opt-in receipt scheduler at controlled-time boundaries; ordinary simulation and the real worker remain unchanged. Share or exactly extract the worker's transactional claim predicate rather than claiming a queued row by calling `accept` directly.

Each test schedule entry is `(request_event, claim_attempt, due_virtual_tick, outcome_id)`. `outcome_id` addresses a sealed, schema-checked fixture for search results, eligible metadata/text, or a bounded Archive error. The private fixture manifest records its SHA-256, pinned UTC epoch, delay policy, and seed. No network request or invented book passage occurs. A fixture response is available only after the matching job was transactionally claimed; the request event is always earlier than its receipt event.

At each virtual boundary, process in this deterministic order:

1. Advance ordinary ecology and finish any movement arrival through `Simulation.advance_controlled(T)`.
2. Claim a due queued Archive job with the same enabled, `retry_at`, `next_at`, status, and attempt rules as `Research.run`.
3. Deliver only a scheduled response due at `T` through `Research.accept` or `Research.reject`; these methods alone write durable receipts and cache/history changes.
4. If a decision is due at `T`, prepare its observation after those receipts. Run exactly one model call and revalidate its selected action at commit.

Use a stable tie key `(due_virtual_tick, request_event, claim_attempt, outcome_id)` for multiple mock completions. The unique pending-job rule normally limits this to one. This order is a **qualification convention**, not a claim that concurrent production threads have a total order at the same physical instant. Record the convention with every trace so matched arms use it identically.

### Receipt relative to inference

| Timing | Model-visible behavior and commit order |
| --- | --- |
| Before observation | Deliver the receipt before `prepare_decision`; the result, status, and eligible books may appear in that decision's observation. |
| During inference | Freeze the observation already sent to the model. After the provider returns, advance virtual time by the measured or sealed inference duration, crossing any scheduled receipt boundary **before** revalidating and committing the proposed action. The model does not retroactively see the receipt. A stale proposed action may be rejected by ordinary validation. |
| After inference/commit | Commit the decision first; deliver the receipt at its later virtual boundary. The next observation can see it. |

The current `advance_controlled` has no receipt callback, so the during-inference case requires a narrow opt-in boundary hook. Merely accepting immediately after every outbound decision would erase this distinction and is disallowed. No concurrent mock thread should mutate the world behind the virtual clock.

## Retry, cancellation, restart, and cutoffs

- Preserve the one-job invariant and the request's decision ID. One outbound decision creates at most one request event/job; a retry remains the **same** request event with a higher claim attempt. A duplicate scheduled completion must not create another receipt or accepted decision.
- Temporary `reject` requeues according to the existing exponential `next_at` and global `retry_at`; claim only after both gates permit it. A permanent failure writes one `archive_unavailable` event and remains failed.
- Disabling Archive access cancels queued/running jobs; a late mock result must be ignored. Interruption before delivery leaves the job pending. On restart, `Research.recover` requeues running jobs; the adapter reloads the sealed fixture schedule and reclaims only when eligible. Never fabricate elapsed downtime work.
- **Verified source limitation:** `Research.active_job` checks running status and enabled state, but not the task's attempt generation. The ordinary worker is serialized, yet a timed adapter with delayed old responses could confuse a newly reclaimed attempt. Before parity qualification, the shared claim/accept contract must reject stale attempt tokens using the existing `attempts` column or another explicitly reviewed mechanism. No schema change is assumed here; this is a required implementation gate.
- Keep simulated duration and wall inference time separate. The outer monotonic wall cutoff and simulated-time limit both stop new claims and decisions. At a cutoff, preserve the partial disposable DB, queued/running job status, raw request/receipt trace, and sealed manifest. Do not auto-deliver a pending response or count a missing receipt as success. The existing fail-closed outbound refusal remains until the adapter passes its tests.

## Required deterministic test matrix before any model trial

| Fixture | Acceptance evidence |
| --- | --- |
| Due before observation; due during inference; due after commit | Exact model-visible observation snapshots and ordered request/receipt/decision event IDs. |
| Ecology, movement arrival and receipt at the same virtual tick | Stated tie order, one arrival, one receipt, repeatable trace from byte-identical starts. |
| Empty or unchanged search result, eligible text and rights refusal | Truthful status, no fabricated book or passage, one durable receipt/failure where applicable. |
| Temporary retry, late stale response, disable/cancel, restart/reclaim | Correct `attempts`, `next_at`, attempt token, terminal status and no duplicate receipt. |
| Duplicate model decision, duplicate response, interrupted trace write | At most one accepted action per decision ID; authoritative DB/trace reconciliation without duplicate event IDs. |
| Wall cutoff during inference or pending receipt; simulated cutoff first | Partial trace and DB sealed, no extra arm, no synthetic catch-up, owned resources released. |
| Paired mock worlds from identical checkpoint and schedule | Same decisions, world transitions, receipt times and hashes under deterministic provider output. |

Run the scoped Archive and accelerated-harness CPU suites first. A later small disposable real-model trial may test behavior only after functional parity, owner resource authorization, and an integrated source review. Mock actions do not establish autonomous Archive use.

## Alternatives and rollout

| Approach | Benefit | Cost/risk |
| --- | --- | --- |
| **Minimal controlled adapter (recommended)** | Reuses `Research` persistence and one model call; only an opt-in virtual boundary hook and shared claim/attempt validation are needed. No production event engine rewrite. | Requires explicit same-tick convention and tests for response timing during inference. |
| General event-queue refactor | One scheduler could eventually coordinate every world subsystem. | Changes production ecology, movement and research timing together; larger migration and regression surface without evidence of need for this qualification gate. |

The first implementation should be additive and off by default. Store the deterministic schedule outside owner worlds as sealed test evidence; world schema need not change if the existing attempt counter is sufficient. Rollback removes the controlled adapter and resumes the present fail-closed outbound refusal. Preserve disposable snapshots and reports. Any change to the shared `Research` claim/attempt check must be separately reviewed for production compatibility before integration. No owner-world migration or production activation is authorized by this design.

**Design-source check:** `python -m unittest tests.test_archive_receipts tests.test_mimir_accelerated -q` completed 12/12 CPU tests in 4.421 seconds, exit 0. `git diff --check` passed. This checks the cited current contracts; it does not qualify the unimplemented timed adapter.
