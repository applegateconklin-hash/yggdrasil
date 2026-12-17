# MIMIR route and progress: 50-decision GPU diagnostic

**Disposition: FAIL for behavioral qualification. No production activation.** The revised candidate was implemented and passed the earlier functional gate, but this short autonomous trial did not restore movement or environmental interaction and produced a longer reflection streak. It is not the full matched production go/no-go qualification.

## Scope and controls

The owner requested 50 decisions per variant at a five-second minimum decision interval, adding the existing production baseline as a third variant. The hard restoration deadline remained December 16, 2026, 19:55:21 PST. The three variants were production baseline `d6df2b787a1022e51ffbafed7a99d82adbbe5ae4`, failed MIMIR `0b8c4b7e02bcb431bb89b8af0ae5b15f13ceb0e0`, and revised MIMIR `381527905102cb5c09bc90287d205adfb5df51ee`. Only the **journals** fixture was run for this expedited gate. Reading and intention fixtures remain untested here.

All recorded Ollama requests used `qwen3.8:27b`, digest `aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813`, Ollama `0.40.22`, `think=false`, temperature `0.65`, context `4096`, output cap `640`, and the seeded name **Linden** with self-description “I have been learning this place and keeping a few notes about it.” Request audits verified all 73, 57, and 50 calls respectively. Each trial world used a five-second minimum interval. Chosen activities still took their ordinary simulated duration; the interval did not force a new decision every five seconds.

The three source snapshots had the same synthetic location, seeded description, configuration, table counts and world-state fields other than the randomly created resident ID. They were generated in separate guarded attempts, so they were **semantically matched but not byte-identical**. This is a qualification limitation. The candidate versions deliberately changed memory and recent-outcome context. In the first actual request, all three versions offered the five movement choices from the Archive. The baseline and revised system prompts contained the route cue; the failed candidate did not. The revised prompt therefore exposed the intended route change, but this arm does not show that the resident acted on it.

## Equal 50-action prefixes

| Measure | Production baseline | Failed MIMIR | Revised MIMIR |
| --- | ---: | ---: | ---: |
| Time from first to 50th action | 6.41 min | 15.28 min | 15.99 min |
| Reflections | 29 | 35 | 37 |
| Longest reflection run | 5 | 6 | **23** |
| Reads | 14 | 14 | 10 |
| Distinct local passages | 5 | 8 | 8 |
| Repeated local passages | 9 | 6 | 2 |
| Near-duplicate journal entries | 3 | 1 | 3 |
| Moves | 0 | 0 | 0 |
| Distinct environmental interactions | 0 | 0 | 0 |
| Linked completed intentions | 0 | 0 | 0 |
| Validation, malformed or inference failures | 0 | 0 | 0 |

The baseline continued to 73 actions in its fixed ten-minute arm and then made **3 moves and 3 distinct environmental interactions**. The failed arm was stopped at 57 durable actions when the owner clarified the 50-action goal. The revised arm stopped cleanly at exactly 50 and reopened with its identity intact. Their later behavior is therefore unobserved and cannot be compared with baseline actions 51–73. The revised candidate reduced rereading of the same passage in this fixture, but its 23-entry reflection run and zero movement fail the behavioral gate. No forced actions, quotas, model change or production migration were used.

The 50-decision target was reached in three independent disposable worlds over four guarded operator attempts. Two intermediate attempts were stopped cleanly while the measurement procedure was narrowed to the owner's count-based rule. All partial traces were retained. Total operator time was **67.21 minutes**; the final restoration completed at **19:26:45 PST**, before the hard deadline. The earlier source commit's 104 automated tests passed; no cognition source was changed during these trial attempts.

## Preservation and evidence

The desktop shortcut still selected Wren's original world. After the final attempt the same backend PID `69464` was ready and Wren was unpaused. Each operator attempt verified the previous pause state and desktop selection on restoration. The private Vesper and Kael checkpoint hashes were identical across all four attempts (`994ed1764e554f8b4f0e3c9ac527c59ec3ead650ce09239e53372d72972d39e5` and `04cb65f3195010f6e754cea562cf4903a571d54fe3d87387bcdb2d7439b15473` respectively). No Vesper or Kael record was changed.

Private root: `D:/YGGDRASIL/data/release-recovery/mimir-route-progress-20261216/`. `three-variant-50-metrics.json` contains the equal-prefix aggregate metrics (SHA-256 `c45915baba291148f05eb454df831c1561b04539743d73eeb438991930af9ad2`). `three-variant-50-seal.json` identifies consistent SQLite backup copies with `integrity_check=ok` and hashes for each raw provider wire and context trace. Sealed database SHA-256 values: baseline `ff1f46500ee1109f77aa20f9595ca73642ddfed11e329eb1791dcb353a58c6ca`, failed `58a5eb927016810654f5486d73f156b5f39a23cbb32584a4c73585b242ce8a57`, revised `d61febf9a719891414e5ca8589c2e4fa07cd69adb42d29a9b6d086519da44b2d`. The original `short-gpu-03/trial/sha256.json` and `short-gpu-06/trial/sha256.json` verified with zero mismatches. One transient SQLite shared-memory file in the interrupted `short-gpu-05` tree changed after read-only inspection; its sealed database and wire traces passed independent hashing and integrity checks. Private raw prompts, journal content and world databases remain outside Git.

**Next gate:** investigate the revised candidate's 23-reflection sequence and compare longer movement and reading fixtures under one byte-identical source checkpoint. Re-run fast grounding and intention checks before any further full GPU qualification. Do not activate revised MIMIR for Vesper on this evidence.
