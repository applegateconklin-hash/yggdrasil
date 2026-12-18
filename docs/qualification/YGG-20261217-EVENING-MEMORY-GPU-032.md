# YGG-20261217-EVENING-MEMORY-GPU-200X2-032

**Executor verdict: PASS for the authorized diagnostic execution. Behavioral benefit remains inconclusive; no production activation.** RIGR accepted 031 with a strict PASS and released this run in dispatch `eb973806b393f1f358ac3911d62100c589aab4a8`. The live-model source was the clean, accepted `b9d3e4ff78a3de687f35640f2ea70e6f5191f7d5`; this report is a later evidence-only commit. OFF and ON used byte-identical starts, serialized requests, and the same accelerated production-completion path. Only the `cognitive.memory` switch changed. No additional arms or retries ran.

## Resource and profile receipts

The primary and Brokkr Engineering Operations calendars were free for 16:00–17:00 PST. A private transparent operations reservation was created for 16:07–17:00 and shortened after resource release to **16:07–16:21** (event ID `31ea9934a5654d26b975fabe09acb8f5`, no guests, Meet or notification). Before launch, the primary Ollama `/api/ps` reported no loaded model; `nvidia-smi` reported 3,969 MiB GPU memory and 7% utilization at 16:06:59. No competing model process appeared in the process inventory. Bambu Studio and OrcaSlicer remained open and untouched. Immediately before launch, both calendars remained free, the source checkout was clean, and the primary endpoint remained unloaded. No owner world or unrelated process was paused or terminated.

The sealed synthetic journals fixture SHA-256 was `0b7a9f02882c1ce9847add3ac14cb00347263838f8439de3dafe0e8fb53a1355`, resident **Linden**, self-description **“I have been learning this place and keeping a few notes about it.”** The two arms copied the same fixture before changing memory. Actual request audit verified `qwen3.8:27b`, digest `aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813`, Ollama `0.40.23`, `think=false`, context 4096, output limit 640, temperature 0.65, no seed, and identical first offered action/schema hashes. Preflight made three requests. The isolated process PID was 31296, with full GPU residency `size=size_vram=16,699,799,631` bytes and context length 4096. The sealed v2 wire audit accepted 200 requests per arm and excluded the three preflight requests. Peak observed total GPU memory was about 21.7 GiB; no new competing loaded model appeared on the primary endpoint.

The launcher began **16:07:13 PST**, ended **16:19:45 PST** (12 minutes 32 seconds wall time), and exited 0. The owned Ollama child also exited 0, about **40 minutes 15 seconds** before the 17:00 boundary. Its hard inference cutoff was 16:58, reserving 120 seconds for restoration. After exit, the primary endpoint still returned `{"models":[]}` and GPU memory returned to 3,948 MiB at 16:20:02. The private reservation was closed early. The launcher forecast 1,562.6 seconds for the pair after preflight; actual completion was faster. Neither source nor production settings were changed during the run.

## Durable outcomes

| Metric, 200-action total | Memory OFF | Memory ON |
| --- | ---: | ---: |
| Qualified / durable / trace actions | 200 / 200 / 200 | 200 / 200 / 200 |
| Attributed model requests | 200 | 200 |
| Unqualified durable, rejected, late, cancelled | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 |
| Arm wall / simulated / inference seconds | 375.8 / 3,625.6 / 369.5 | 353.6 / 3,454.4 / 347.3 |
| Median request latency, seconds | 1.227 | 1.187 |
| Median input / output tokens | 2,232.5 / 16 | 2,098 / 14 |
| Input / output tokens total | 441,896 / 10,886 | 417,590 / 9,814 |
| Reflections / longest consecutive reflection run | 90 / 3 | 84 / 6 |
| Recurrent journal topics / reused journal titles | 72 / 7 | 50 / 3 |
| Near-duplicate journals by the existing lexical metric | 0 | 0 |
| Local reads / distinct passages / repeated passages | 52 / 8 / 44 | 45 / 11 / 34 |
| Unchanged catalog results | 18 | 14 |
| Moves / distinct environment interactions | 6 / 7 | 7 / 4 |
| Browse / inspect / search | 19 / 3 / 2 | 15 / 9 / 8 |
| Idle / rest / writes | 21 / 1 / 0 | 23 / 0 / 2 |
| Companion adoption / meetings | 1 / 1 | 1 / 6 |
| Linked completed intentions / Archive reads / practical crafts | 0 / 0 / 0 | 0 / 0 / 0 |

Prefix measurements from actual durable event IDs, not a scripted action stream:

| Accepted actions | OFF: reflection / move / distinct passage / recurrent topics | ON: reflection / move / distinct passage / recurrent topics |
| ---: | ---: | ---: |
| 50 | 21 / 6 / 2 / 13 | 15 / 2 / 8 / 4 |
| 100 | 48 / 6 / 8 / 34 | 37 / 5 / 11 / 16 |
| 200 | 90 / 6 / 8 / 72 | 84 / 7 / 11 / 50 |

The ON arm had fewer recurring topics, repeated passages and unchanged catalog results, and it reached more distinct passages. It also had fewer distinct environmental interactions and a longer maximum reflection streak. Both arms kept reflecting frequently and repeatedly reading passages; neither completed a linked intention or craft. Movement in OFF stopped after its early actions, while ON moved later. These are observations from **one stochastic, order-fixed OFF→ON pair**, with no seeded model randomness. The arms have different measured inference latencies, which the accelerated driver adds to simulated time; simulated durations therefore differ. The lexical near-duplicate metric is less sensitive than the recurrent-topic metric. This run cannot attribute a stable behavioral improvement to memory, establish resident wellbeing, or qualify production deployment.

## Evidence and preservation

All raw requests, traces, disposable world databases, status, wire review and blind journal packet are **private** under `D:/YGGDRASIL/data/qualification/evening-memory-032/run-20261217-1607/`; do not publish their resident text. The launcher sealed 37 artifact hashes; independent readback found zero mismatches. The seal manifest SHA-256 is `D5F96F13ECEDEEA8F4D9A8B63F53A219EF686B0E233C1D5680FB16532CB6C631`; `status.json` SHA-256 is `F06E8D49AD0DDC6E113073FCBD65B66147CB2C22543058F9177F9953EB23A5DC`. A text-free, reproducible private summary is `D:/YGGDRASIL/data/qualification/evening-memory-032/sanitized-summary.json`, SHA-256 `2CC56E006F2ADABF33E24297E755CFA8C1A1DD6D2B11AEA866EAA6B8DD9F72F9`; its analysis script SHA-256 is `1F2807C4BB2D60E2E5CFE913193164A147A6FD425FB2A01DB82B4314C88323D0`. The OFF and ON original action trace hashes are respectively `8e3fdc3fa89bc37b511757d70b09cf81ce11ba13211249b20584d4dfe0d8d240` and `7269fafeabe299af8262b30792777c6dd0cf27a87bc14b7144993452694d988b`. The owner worlds and primary Ollama configuration were not opened or changed. No MIMIR deployment occurred.

Next decision belongs to RIGR: independently review the sanitized comparison and decide whether memory merits a separate, counterbalanced diagnostic experiment. This one pair satisfies the requested execution gate but is not a behavioral effectiveness gate.
