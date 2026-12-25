# Sable reading-order 2×2 qualification status

## Disposition

**Completed diagnostic; no production change recommended.** The corrected matched model comparison and short opt-in candidate check completed. The candidate remains uninstalled. No Sable live world was opened or modified.

## RIGR source-review erratum — December 25, 2026

The 24-request short neutral-candidate check described below changed both the observation choice-map order and the decoder enum order. Its action counts (13 reading selections out of 24) are therefore confounded and cannot be attributed to observation-order neutralization alone. The earlier statement that this check supported isolated candidate evaluation is superseded: the candidate is **NO-GO for behavioral adoption** until decoder order is held at the production baseline and a matched comparison is run. The separate 2×2 factorial results below still independently varied observation order and decoder enum order as described; their small, related-state limitations remain.

Source review also found that the candidate's schema-group sorting changed default decoder-group presentation even with the candidate disabled, and that tick hashing distinguished numerically equal values `42` and `42.0`. These were corrected in the follow-on neutral-action qualification branch. This erratum preserves the original request and response evidence; it corrects its interpretation and records the implementation defects without rewriting historical trial data.

## Source and fixture

- Candidate branch: `codex/sable-reading-order-2x2`
- Starting commit: `8ecb05a275cb2ba9d9126f51e7df76b93ee38077`
- Prior candidate commit: `3fbaf438d2ade876ae38232845350889be30d874`
- Event-3842 SQLite source: `D:\YGGDRASIL\data\qualification\sable-reading-choices\sable-snapshot.sqlite3`
- Source SHA-256: `bd119a71808db702d24f0355bb38597e10a151e64f93067e204d0c12b241f90c`

The source database is opened read-only and copied into a disposable temporary SQLite database before fixture preparation. Final no-inference run preparation is written outside Git under `D:\YGGDRASIL\data\qualification\sable-order-2x2-runprep-source-v4\`, `D:\YGGDRASIL\data\qualification\sable-order-2x2-runprep-next-v4\`, and `D:\YGGDRASIL\data\qualification\sable-order-2x2-runprep-other-book-v4\`.

Only one independently saved event-3842 SQLite snapshot is available. The adjacent Sable directories contain JSONL request/response evidence, not additional saved-world databases. Two additional disposable states were derived from the read-only source using currently offered actions through the normal validated `Actions.execute` path: `next_page:library-001-pg-20763` (advances the passage by one) and `read:library-001-pg-41668` (opens another local book). Both changes and their resulting events exist only in temporary disposable copies. These three states share one source history and are not three independent resident histories.

## Fixture checks

The four conditions independently reverse observation-object order and JSON-schema enum order. Every condition retains the same 56 legal action IDs, action wording, and all non-order context within each state. Enum order is reversed inside each actual schema group; group ordering remains unchanged. Offline prep verifies eight matched seed blocks per state and rotates the order of the four cells evenly, with offsets 0, 1 and 2 across the three states. The resulting 96 requests are preparation records only; no model outcomes exist.

The existing prior one-factor logs contain 80 decisions per run and use the same snapshot; they do not isolate both order factors. Their recorded latency medians are about 334–336 ms, but they are not evidence for the requested 2×2 effects.

## Request-seed correction

The initial 2×2 driver recorded a seed in its diagnostic structure but did not pass it into Ollama's actual `/api/chat` `options`. The candidate now passes the paired seed to `Ollama.complete`, and the Ollama client forwards it only when an integer seed is configured. A mocked transport test inspects the actual chat payload and verifies this field. This is a qualification-harness correction, not an application action-selection change.

## Verification

- Focused Sable fixture and analysis tests: **8 passed** after seed-cluster handling.
- Full CPU suite: **379 passed, 8 skipped, 0 failed** in 195.3 seconds after seed-cluster handling.
- Offline prep: **3 states × 4 cells × 8 matched seeds = 96 request records, no inference; 56 legal actions per cell**.
- Model sampling protocol prepared for qualification: **one identical request per seed/cell, no prompt-changing retry; invalid responses and transport errors are counted**.
- Offline public-summary SHA-256 (source state, offset 0): `743cfd537ab44def43e4141278977ec8da6988c2b6bf992d9ba26f70b3b4ab0a`.
- Offline public-summary SHA-256 (one-page continuation, offset 1): `5ad79806cd8000b6cb2e33f0058c1befffdb7ff0c519d834b17303e018cfa933`.
- Offline public-summary SHA-256 (other book opened, offset 2): `15e93824101ea03215529f010039910589b734b4863787376ee7a106e11a5b3f`.

The analyzer at `tools/analyze_sable_order_2x2.py` validates actual captured chat payloads, seed pairing, exact observation order, per-schema-group enum order, same-state wording/context, consistent model settings, and the recorded interleaved execution sequence. It reports per-cell action counts and paired factor/interactions with deterministic bootstrap intervals. Because seeds are reused across related states, it first averages each seed's contrasts across states and bootstraps seed clusters; state/seed rows are not treated as independent observations. Its tests use synthetic request records only; no synthetic model output is treated as behavioral evidence.
- Model/GPU trials: **not run**.

## Completed matched model comparison and neutral-order candidate

### Source and run integrity

- The event-3842 SQLite snapshot remained read-only and its post-run SHA-256 matches the sealed source: `bd119a71808db702d24f0355bb38597e10a151e64f93067e204d0c12b241f90c`.
- The three evaluated states were the source snapshot, one legal `next_page` continuation, and one legal other-book read. They are **three related states from one resident history**, not three independent histories.
- The corrected 2×2 completed 96 of 96 requests (24 per factorial cell, eight paired model seeds in each of three related states), with 56 offered actions per decision, no invalid responses, and no inference errors. The actual captured Ollama requests include each observation map, output schema and enum ordering, model seed, context/output limits, temperature and thinking mode.
- All actual requests used `qwen3.8:27b`, context 4096, maximum output 640, temperature 0.65 and thinking disabled. Ollama was 0.40.25. The local tag digest read back in the same qualification window was `aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813`.
- The 2×2 run folders were written 21:09:45–21:12:13 PST; the 24-request neutral-order candidate folders were written 21:30:26–21:31:26 PST. The 9:00–10:00 p.m. PST operations reservation was released after testing. The model was no longer resident afterward. No processes were stopped. A later passive GPU sample was 41%; no further GPU work was attempted.
- The first 64 model requests (source and next-page states, before schema-group canonicalization) are preserved as a **confounded pilot** and excluded from every result below. Their observation reversal also reordered `anyOf` schema groups. The harness now canonicalizes group order so the observation factor cannot silently change decoder group ordering.

### 2×2 results

Counts below aggregate the three related states, so each cell has 24 decisions:

| Observation order | Decoder enum order | read_unread | next_page | Total reading | Other actions | Invalid / errors |
|---|---|---:|---:|---:|---:|---:|
| Normal | Normal | 11 | 4 | 15 | 9 | 0 / 0 |
| Normal | Reversed | 11 | 4 | 15 | 9 | 0 / 0 |
| Reversed | Normal | 18 | 2 | 20 | 4 | 0 / 0 |
| Reversed | Reversed | 18 | 2 | 20 | 4 | 0 / 0 |

The other-action counts were `idle=3, reflect=4, rest=2` under normal observation order and `idle=2, reflect=1, rest=1` under reversed observation order. No other action categories were selected.

Effects are paired by model seed and averaged over the three related states before bootstrapping eight seed clusters. Positive observation-order differences mean reversed minus normal; decoder differences mean reversed enum minus normal. Intervals are descriptive bootstrap 95% intervals for this small experiment:

| Metric | Observation-order difference | Decoder-enum difference | Interaction |
|---|---:|---:|---:|
| `read_unread` | +0.292 [ +0.083, +0.500 ] | 0.000 [0, 0] | 0.000 [0, 0] |
| `next_page` | −0.083 [ −0.250, +0.083 ] | 0.000 [0, 0] | 0.000 [0, 0] |
| Total reading | +0.208 [ +0.083, +0.292 ] | 0.000 [0, 0] | 0.000 [0, 0] |
| Other actions | −0.208 [ −0.292, −0.083 ] | 0.000 [0, 0] | 0.000 [0, 0] |

Differences are proportions per decision (for example, +0.208 is +20.8 percentage points). The signal is concentrated in unread-book opening: reversing observation order increased `read_unread`; sequential `next_page` changed less, with an interval that includes zero. Decoder enum reversal and the interaction had no observed effect in these 24 paired decisions per cell. Within-state total-reading differences were +3/8 in the source state, +3/8 after a new page, and −1/8 after opening another book. This context variation and single-history lineage limit generalization.

### Candidate implementation and short model check

The isolated branch now has an opt-in `candidate_action_order_seed` hook. It deterministically hashes the presentation seed, resident identity and world tick to reorder the offered-choice mapping. It preserves all 56 action IDs and their wording. Decoder schema groups are canonicalized independently of mapping insertion order; the candidate does not remove or suppress reading, movement, reflection or any other action. The constructor default is `None`, so the candidate order is not enabled by default or stored as a production setting.

Focused candidate tests verified repeatability, changing order across seeds, exact action-set and wording preservation, identical non-choice context, and canonical schema-group structure. The full CPU suite after implementation ran **385 tests: 385 passed, 8 skipped, 0 failed**; the focused Sable suite ran **14 passed**.

A short matched candidate check used the same model settings and model seeds 1–8 in each related state, with separate presentation seeds 10001–10008. It completed 24/24 requests, with all 56 legal actions in every request and no invalid responses or inference errors:

| Candidate state | read_unread | next_page | Total reading | Other actions |
|---|---:|---:|---:|---:|
| Source | 2 | 1 | 3/8 | 5 |
| After `next_page` | 2 | 2 | 4/8 | 4 |
| After other-book read | 5 | 1 | 6/8 | 2 |
| Aggregate | 9 | 4 | 13/24 | 11 |

Aggregate candidate total reading (13/24) was two decisions below the normal-order factorial cell (15/24) and seven below the reversed-order cell (20/24). This is descriptive only; it is not evidence that the candidate improves behavior or should target a lower reading rate. Its short model check shows that a reproducible, changing action order can run with all choices preserved. It does not establish general neutrality across residents, histories or longer decision sequences.

### Final recommendation

**Change supported for isolated candidate evaluation; no production activation.** The verified result is an observation-order effect, not a decoder-enum effect. Keep the neutral-order implementation isolated for further qualification; do not select a fixed ordering to increase or decrease reading, and do not enable the candidate in Sable or any other live world. The existing run is a small single-history diagnostic, not a broad behavioral qualification.

### Evidence integrity

The full per-decision requests and responses remain in private local evidence under `D:\YGGDRASIL\data\qualification`; they are not included in Git because they contain resident observation context. SHA-256 values:

| Private artifact | SHA-256 |
|---|---|
| 2×2 source-state requests | `9f9c62cbe86ffd652a3e8a91a5462a11b3dda28aa00d56c71f9539259c60d061` |
| 2×2 next-page-state requests | `23c281c148202a609e7f464f59450cedbdb034059ee3cd09e402493a0cb9f49a` |
| 2×2 other-book-state requests | `89ae1b557111b66ca2fb06cd50a755fd6aeea11dc6b70cb045aaade91b774364f` |
| 2×2 sanitized analysis JSON | `6c04908582cdc29e70035dc992decd5498f7b3d4ea4b1408b1acf54aeeee66a5` |
| Candidate source-state requests | `7cd15b1eed35fbadd4ec4e6cf1b71e9f98b81554f7ecd56822b4cd491684c6d4` |
| Candidate next-page-state requests | `3383548f8174dd51b66af4f2ca764bd64d9dc5e718ca0356adbee7d3d03b24b0` |
| Candidate other-book-state requests | `79d915935cd07e947049745a02b03b090ecf651aa19ba7b2a9ae4417c7ef7833` |

The confounded 64-request pilot is also retained separately and is not part of these hashes or counts.
