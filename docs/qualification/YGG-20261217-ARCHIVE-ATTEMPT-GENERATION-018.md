# ARCHIVE-ATTEMPT-GENERATION-018

Verdict: **PASS for scoped CPU/mock stale-attempt protection**, pending independent coordinator review. Exact source parent `ca70e8bdd2f8e003a706a71dfdf340201dd5d8a4` (accepted F2), isolated branch `codex/ygg-archive-attempt-generation-018`. The prerequisite was identified in accepted design `42bdd3529f8b6a55eb83f212dd6e5c6c71a8454e`; historical F2 and 011 evidence are unchanged.

## Red failure and narrow correction

`Research.run` and the existing manual claim fixture copy a queued `ia_jobs` row **before** incrementing `attempts`, then mark it running. `active_job` previously checked only request event, running status and Archive enablement. After a temporary retry or restart/reclaim, an old task could therefore accept or reject against the *new* running attempt for the same event.

Before product mutation, two expanded deterministic tests failed on the exact F2 source: after generation 2 began, the generation-1 completion/rejection changed persisted event/job/runtime fingerprints. Private red log `D:/YGGDRASIL/data/qualification/archive-attempt-generation-018/red-tests.txt` SHA-256 `C3D8507B60A8A7E7D703B3F3B291EC94DC4AEB8004AE7A598672C4990ADA5DC1` preserves both failures. The tests fingerprint world, events, job, runtime, book, text, search cache, history, bookmarks and notes before and after both stale calls. They then verify a current-generation result or failure still follows the normal path.

The only runtime change is in `yggdrasil/research.py`: `active_job` now also requires the durable `attempts` count to equal the task's pre-claim snapshot count plus one. A task from an earlier generation cannot mutate a reclaimed job, while the current claim still completes normally. The existing retry increment, 25-second relative backoff, cancellation, duplicate suppression and worker/manual task format were not changed. No schema or timed scheduler was added.

## Verification and boundary

Archive receipt plus Internet Archive focused CPU mock suite: **14/14 PASS in 1.599 s**. Full quiet CPU regression: **128/128 PASS in 51.982 s**, all 25 expected test modules retained. `compileall` and `git diff --check` passed. Private full log `D:/YGGDRASIL/data/qualification/archive-attempt-generation-018/full-cpu-tests.txt` SHA-256 `759C93F2299985B1D366DF39FE969A1B5133F8E2E35590F545FCDF7CA05FFD51`.

No outbound Archive request, actual model call, GPU, owner world, production process or deployment was used. This qualifies only persistence of attempt-generation checking under deterministic mocks. Accelerated asynchronous receipt ordering and live Internet Archive behavior remain unqualified and require separate implementation and authorization.
