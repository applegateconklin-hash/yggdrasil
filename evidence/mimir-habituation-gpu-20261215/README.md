# Habituation GPU comparison, disposable worlds

Candidate runtime source: `3d4254a6e36cd10860ae2fa87fbf943465d1b787`. Both arms copied the same sealed, unawakened SQLite input. They used installed local `qwen3.8:27b` digest `aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813`, `num_ctx=8192`, `num_predict=1600`, temperature `0.65`, the same decision interval, timeouts, retries and 118 available local readings. External Archive access was disabled in both. The optional `habituation` flag alone differed. Each resident chose all actions through real inference for 45 minutes from awakening, sequentially without a visitor. This candidate branch precedes the experimental import-only filter; its 118-book catalog is held equal within this pair and should not be conflated with the separate 100-book context trial.

| Measure | Off | On |
| --- | ---: | ---: |
| Accepted decisions | 120 | 175 |
| Journals | 53 | 68 |
| Near-duplicate journal themes, lexical overlap ≥0.5 | 1 | 4 |
| Longest same-kind run | 8 | 4 |
| Wait actions | 35 | 14 |
| Distinct local books opened | 6 | 8 |
| New local passages | 6 | 8 |
| Book page advances | 0 | 0 |
| Movement actions | 0 | 10 |
| Persisted workbench creations | 0 | 5 |
| Material recipe completions | 0 | 0 |
| Completed self-selected intentions | 0 | 0 |
| Inference/validation errors | 0 | 0 |
| Mean inference latency | 2.34 s | 2.31 s |
| Peak sampled GPU memory | 22,019 MiB | 22,392 MiB |

The enabled arm selected more varied environmental actions, moved through eight locations, and saved five authored craft artifacts. It also made **more** near-duplicate journal entries under the stated lexical test. Neither arm advanced beyond a first passage, completed a material recipe or completed an explicit intention. The off arm had almost no repeated-theme baseline to suppress. This one ordered stochastic pair is useful observational evidence but cannot establish durable improvement or attribute all differences to the feature. **Behavioral qualification: BLOCKED.** The feature remains off in the owner world; this test does not authorize production activation or alter the frozen overnight MIMIR comparison.

`summary.json` contains derived measures. The CSVs contain elapsed time, action kind and selected capability, without authored text. Full worlds, raw action exports, inference metrics and resource samples are private. Raw action CSV SHA-256: off `03978b19f67dbd9867be1dda841b00d96c922693507e11b2264f74b16ffab445`, on `eadcab753ae8a91eb4429af62db5d622cce233c64d0101fbce5365726ebcc37c`. Verified checkpoint SHA-256: off `4a40be36a29aa083a131d99c45c9523e143d2adf046f06eca95247bdc1a02bb5`, on `0d94ef05cae2d4f23449896e8c4026ff3e05413ca4c019bda9c87f0a8eae29e4`.
