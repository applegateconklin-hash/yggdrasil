# Evidence-linked memory grounding — 17 December 2026

Assignment: YGG-20261217-MEMORY-GROUNDING-002. Exact engineering base:
`72480d54c297d19d0e32cfbf426b05c4180c271c`. CPU-only disposable
fixtures. No owner world, production configuration, model inference or GPU
resource was changed.

## Verified gaps and scoped correction

The candidate `cognitive.episodes` queried only the newest 256 indexed
memories. An exact older match was therefore invisible after 300 newer
unrelated memories, despite the existing `memory_terms` index retaining it.
The candidate also received only the location/interest/plan topic from
`Simulation.observation`; the pending visitor message was supplied to legacy
`recall` but omitted from `cognitive.project`. When cognitive memory was
enabled, its section replaced the legacy recalled-memory section.

The cognitive lookup now considers a bounded recent set and indexed matches
for at most 16 explicit cue terms and 18 contextual terms. Explicit
conversational cues rank above location/plan terms. The lookup uses the
existing indexed `memory_terms` table; there is no new schema or inference
call. Non-conversational visitor-origin memories are excluded in the same way
as legacy recall. An unmatched journal is not selected solely because it is
recent. Category limits and in-context near-duplicate suppression remain;
the source memories and journals are untouched. The pending visitor body is
passed as the explicit cue. Other cognitive switches, action offers and the
legacy switch-off path are unchanged.

## Deterministic evidence

- An observation memory and a visitor conversation about a nacre lantern
  remain visible after 300 newer unrelated memories. A visitor arrival memory
  and a different actor's owned/witnessed memory with the same words remain
  hidden. The observation has `experienced` basis, the conversation
  `communicated`, and a linked reading discovery `learned`.
- An explicit visitor cue selects the matching observation ahead of a newer
  South Gate location memory. The actual model-visible controlled decision
  includes the pending reply offer and the matching episodic memory.
- Two retained, near-duplicate journal memories produce at most one contextual
  excerpt for a matching topic. Their basis remains `authored`; neither
  appears merely due to recency with an unrelated cue.
- Rebuilding `cognitive_memory_index` preserves every indexed row exactly
  in the fixture. The original memories and events are not altered.
- The 304-plus-memory lookup is bounded by a 500 ms deterministic test gate.
  The two focused cases together completed in 0.189 seconds on the local
  Windows host; this is a test runtime, not a production latency guarantee.

Focused command:
`python -m unittest tests.test_cognitive_workspace.CognitiveWorkspaceTests.test_older_relevant_memory_and_visibility_survive_rebuild tests.test_cognitive_workspace.CognitiveWorkspaceTests.test_journal_dedup_and_pending_visitor_cue_are_model_visible`
— **2 tests, 0.189 seconds, OK**. Complete cognitive module:
`python -m unittest tests.test_cognitive_workspace`
— **7 tests, 0.812 seconds, OK**. Full clean branch:
`python -m unittest discover -s tests -t .`
— **124 tests, 52.700 seconds, OK**.

This is functional correctness only. The December 17 memory on/off GPU pair
was run against an earlier source and remains preliminary. Its behavior
cannot qualify this changed retrieval code. Actual model attention, token
use and stochastic behavioral benefit remain unverified.

Disposition: **PASS** for the scoped CPU correctness assignment; behavioral
effectiveness and production activation remain **BLOCKED**.
