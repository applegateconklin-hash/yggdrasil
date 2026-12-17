# YGG-20261217-MEMORY-CUE-CONFLICT-010

Verdict: PASS for scoped CPU functional retrieval. Behavioral effect and production acceptance remain unqualified.

Exact accepted source base: 63360ddaa839e5e663c619224ee6a9467a4bbf8e. Branch: codex/ygg-memory-cue-conflict-010. Accepted deterministic making fixture is a separate test-only overlay, blob 2458474c3cc3225b958fa8b01713a3b24a19894c.

## Source-level findings

A memory with six secondary place/context matches could outrank a memory matching the visitor's direct conversational cue because `episodes` used `8*direct + 4*secondary + recency`. A second test showed that `memory_terms` indexed a cue at position 121, but `cognitive_memory_index.terms` retained only 96 terms; the candidate entered through the legacy index yet scored as unrelated. Both focused tests failed against the accepted base before the correction. The initial second fixture also had a setup error because `Store.remember` returns no ID; it was repaired using the saved event to locate the memory.

The correction ranks direct cue overlap before secondary context overlap, then recency and source event ID. It includes bounded legacy-index matches when ranking candidates. A single bounded query recovers indexed tail terms for recent candidates outside the per-term top-40 selection. It does not change source memories, journals, actor visibility, legal actions, other cognitive switches, schema, or model settings.

## Selection contract and limits

Within the candidate pool, a direct cue match ranks ahead of a context-only match. Recent candidates comprise the latest 128 memories plus 48 nonjournal memories; per-term lookup adds up to the latest 40 visible memories for each of at most 34 query terms. The legacy index covers the first 192 distinct terms in each memory. Category caps (one journal, two per other category), near-duplicate suppression, and the six-episode context ceiling still apply. No guarantee is made for an older memory excluded by those candidate limits or for a term beyond the legacy index. Equal relevance and recency use newest source event first.

## Evidence and protection

Three new deterministic fixtures cover direct-versus-many-context ordering, a position-121 legacy term after 310 newer events, actor isolation, stable equal-score ordering, and a recent tail match beyond the per-term top-40 cap. Focused: 3/3 PASS, 0.218 s. Full quiet CPU suite: 128/128 PASS, 52.413 s, exit 0. `git diff --check`: PASS. Full private log: D:\YGGDRASIL\data\qualification\memory-cue-conflict-010\full-cpu-tests.txt. No owner world, GPU, real Ollama inference, production service, or other project was changed. These tests establish retrieval correctness, not autonomous behavioral improvement.
