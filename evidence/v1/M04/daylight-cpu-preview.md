# MIMIR daylight CPU preview

On December 15, 2026, a read-only snapshot of the running world supplied both preview arms.
The baseline ran for 480.109 seconds and MIMIR ran for 480.172 seconds. Setup through verified
cleanup took about 16 minutes 24 seconds. Both arms used installed local Qwen `qwen3.8:27b` with
the same starting state, a four-thread CPU-only provider, and a 240-second inference timeout
on the disposable copies. The production backend remained ready on its original process.

| Observed outcome | Current engine | MIMIR |
| --- | ---: | ---: |
| Committed inhabitant actions | 0 | 2 |
| Submitted inference calls | 2 | 3 |
| Journal excerpts recalled in each prompt | 4 | 1 |
| Journal entries written | 0 | 1 |
| Archive catalog browses | 0 | 1 |
| Passages actually read | 0 | 0 |

One baseline call reached its timeout. Shutdown at each arm boundary interrupted an additional
call. The candidate completed both accepted actions before its boundary. Both copies reopened
with their derived identity and paused state intact. The Archive network responses were isolated
fixtures. This preview observed fewer journal excerpts and two voluntary actions. The sample is
insufficient to establish a sustained change in behavior or qualify production activation.

Baseline runtime `d6df2b787a1022e51ffbafed7a99d82adbbe5ae4`.
MIMIR qualification checkout `7d10dd5aa683a729ce1b3df992276e7c16509df8`.
The verified snapshot, copied worlds and provider records remain in the private evidence directory.
The production-matched comparison remains scheduled in the authorized overnight GPU window.
