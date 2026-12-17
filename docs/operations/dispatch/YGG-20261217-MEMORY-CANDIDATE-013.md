# YGG-20261217-MEMORY-CANDIDATE-013

Strict 010 disposition: FAIL against published within-candidate direct-cue ranking guarantee. Scoped red-test corrections and reported 128/128 CPU regression are retained. Remote publication ebeeb20f4035a934e497cb2f322c681b63933a65 verified identical, two ahead/zero behind exact accepted 63360ddaa839e5e663c619224ee6a9467a4bbf8e; accepted making fixture blob verified. No behavior or production failure observed.

## Source-bound assignment
Exact parent ebeeb20f4035a934e497cb2f322c681b63933a65, isolated codex/ygg-memory-candidate-013. Forecast 15–25 minutes. After 012 and remaining bounded F4 test, before 011 if time permits. Preserve 13:45 PST engineering cutoff and 14:00 hard stop; carry forward if no safe time. All CPU/mock only.

## Finding
In cognitive.episodes the supplemental memory_terms query runs on recent_ids before the per-term candidate union. Older candidates admitted through a secondary or another primary term may contain a direct cue at positions 97–192 but be outside that direct cue's top-40 query. They are already in the candidate pool, yet the scorer misses the direct hit. This contradicts the published within-candidate guarantee; outside-pool truncation is not the same issue.

## Acceptance
- Deterministic red test: old, visible candidate outside both recent anchors and direct term top-40, present via a selective secondary term; direct term only in legacy 97–192 tail. Independently establish membership and expected rank through a case where missed direct hit would change ordering/selection (e.g. two direct cue matches vs alternatives). Prove original fails, not just presence in index. Include same-actor and nonvisible actor and category/duplicate behavior as relevant.
- Narrow correction: recover applicable legacy term hits for the entire already-bounded actor-visible candidate union before scoring; chunk or otherwise safely bound SQL parameter and row counts (candidate union up to 176 + 34*40 unique IDs, no unbounded scan). Preserve caps, category rules, ordering, original records, and other switches. No claim to recover outside-pool memories or terms beyond index. Clarify selection guarantee accurately.
- Focused red/green and full quiet CPU regression, actual source and report, remote ref/blob verification. Preserve 010 evidence and previous failures. No schema change, production, real Ollama, GPU, live network, or integration. Stop/report if material redesign required.
