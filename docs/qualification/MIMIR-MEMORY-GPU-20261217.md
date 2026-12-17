# MIMIR evidence-linked memory GPU gate — December 17, 2026

**Overall behavioral disposition: BLOCKED.** One matched 50-decision pair completed and supplies preliminary evidence; it cannot establish repeatable improvement or authorize Vesper activation. Trial execution itself completed by 09:26:52 PST, well before the 10:00 PST hard cutoff. The isolated model was released and the operations-calendar reservation shortened to 09:27. No adjacent block was reserved.

## Scope and preservation

Tested source `19b2833eec19080f5eeef1cbed12c697a9c8b280` on `codex/mimir-workspace`. Both arms copied the same sealed synthetic journals-world SQLite checkpoint, SHA-256 `ba589ea53ba9e0170377c33e446779aa4d123a59f224bec18ce65e14bc8baa78`. Only `cognitive.memory` differed; all other cognitive switches were off, opportunity projection was on in both, and legal action handling was identical. Seeded resident Linden had the same name, self-description and 24 historical reflection entries in each arm. There was no visitor intervention or scripted action choice.

The actual requests used local `qwen3.8:27b`, digest `aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813`, Ollama `0.40.23`, `think=false`, `num_ctx=4096`, `num_predict=640`, temperature `0.65`. The loaded model reported `size=size_vram=16,699,799,631` bytes and context length 4,096. There were 103 captured requests: three preflight, then 50 per arm. No sampling seed was specified by the production inference profile. Raw requests and model-selected action traces remain private.

| Measure | Memory off | Memory on |
| --- | ---: | ---: |
| Accepted actions / cycles | 50 / 50 | 50 / 50 |
| Wall / simulated seconds | 88.70 / 891.00 | 82.53 / 795.36 |
| Inference seconds | 85.97 | 79.33 |
| Reflections | 21 | 20 |
| Longest reflection streak | 2 | 5 |
| Recurrent journal topics | 10 | 2 |
| Reads / distinct passages / repeated passages | 17 / 8 / 9 | 12 / 8 / 4 |
| Moves / unique environmental interactions | 0 / 0 | 3 / 3 |
| Browse / search / idle | 5 / 2 / 5 | 4 / 1 / 4 |
| Other actions | 0 | adopt 1, name companion 1, meet companion 1 |
| Linked completed intentions / recorded failures | 0 / 0 | 0 / 0 |
| Median actual prompt / output tokens | 2,197.5 / 12 | 2,111.5 / 10 |
| Median request latency | 1.141 s | 1.106 s |

Both arms used the accelerated simulation clock: real inference consumed wall time, while activity completion and scheduler intervals advanced simulated time. The `span_minutes` field in the generic action measurer reflects wall timestamps here; the simulated-seconds values above are authoritative for world-time comparison. One stochastic pair cannot separate the memory flag's effect from sampling variation. The enabled arm also had a longer reflection streak. No production qualification or deployment follows from these observations.

## Incidents and evidence

An initial 09:22–09:23 preflight stopped **before any comparison arm** because its estimator incorrectly multiplied the one-time 59.3-second cold model load across 100 warm decisions. The two warm decisions were 0.94 and 2.09 seconds. The estimator was corrected to separate cold loading; a new source commit and new disposable fixture were used for the completed run. The failed preflight and its seal remain private; no evidence was discarded. The operations-calendar event was initially marked opaque; after reading the MODRYX calendar convention it was corrected to transparent. Both incidents must be sent to RIGR under the new communication directive.

Private raw run: `D:/YGGDRASIL/data/qualification/mimir-memory-gpu-20261217-0924`, 19 sealed files, zero SHA-256 mismatches. Seal SHA-256: `6e1e278f4e4af35111342d22d45f3448a31b32fced8d4d64d3b50ac2e151ef15`. Initial refusal seal: `a9a8963ab19077e6c7840e9421f2fe95085ef82970c9bf72c2931ac56c5b4b2a`. Read-only hash inventories for five installed world databases: `D:/YGGDRASIL/data/qualification/mimir-memory-gpu-20261217-owner-worlds-before.json` and `...-after.json`; all five paths and hashes matched. The production Ollama service remained PID 17632, its `/api/ps` empty at release, and GPU memory returned to about 2.85 GiB used. No production YGGDRASIL backend was started or stopped.

Next behavioral gate requires another independently seeded/counterbalanced disposable pair and grounding/continuity fixtures, with a new current-hour resource check and owner/coordinator assignment. No automatic next GPU block or production change is authorized by this report.
