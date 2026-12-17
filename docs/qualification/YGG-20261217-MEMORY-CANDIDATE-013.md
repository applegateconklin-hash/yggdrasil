# YGG-20261217-MEMORY-CANDIDATE-013

Verdict: PASS for the scoped CPU functional retrieval gate. Autonomous behavior and production acceptance remain unqualified. Historical MEMORY-CUE-CONFLICT-010 FAIL and its evidence remain intact.

Exact parent: ebeeb20f4035a934e497cb2f322c681b63933a65. Isolated branch: codex/ygg-memory-candidate-013. Accepted deterministic making fixture inherited unchanged, blob 2458474c3cc3225b958fa8b01713a3b24a19894c.

## Reproduced defect and narrow correction

The previous supplemental `memory_terms` hit query ran before per-term matches finished assembling the candidate pool. A deterministic old visible memory outside both recent anchors and the direct cue's latest-40 matches was admitted through a selective contextual term. Its direct cue at legacy index position 122 was omitted from the 96-term compact projection, so the scorer ranked a newer one-term memory first (event 51 rather than event 1). The test independently verifies actor visibility, indexed term presence, candidate admission path and cap exclusions. It failed against the exact parent before correction.

The correction moves legacy-hit recovery after the entire already-bounded actor-visible candidate union is assembled. Candidate IDs are processed in chunks of 200 with at most 34 query terms (234 bind values per query). No unbounded history scan, schema change, source rewrite, or change to legal actions/other cognition switches was introduced. Within the candidate pool, matching direct cues are now scored consistently even when their term appears in positions 97–192 of the legacy index. The existing recent/per-term candidate caps, category caps, duplicate suppression and tie ordering remain. Memories excluded from the candidate pool or terms beyond the 192-term legacy index remain outside this guarantee.

## CPU evidence and preservation

The red case turns green; another fixture constructs 280 distinct indexed candidates, exercises more than one hit-query chunk and confirms stable newest-first selection. Focused new fixtures: 2/2 PASS in 0.163 s. Full quiet CPU suite: 130/130 PASS in 53.493 s, exit 0. `git diff --check`: PASS. Private complete log: D:\YGGDRASIL\data\qualification\memory-candidate-013\full-cpu-tests.txt. No GPU, real Ollama, owner worlds, production services, live Archive or other projects were touched. No behavioral improvement is inferred from deterministic fixtures.
