# Context and output comparison, disposable worlds

Runtime source: `4e0bee90b95b7978c5af20024dd581b20acbace7`. Actual installed local model: `qwen3.8:27b`, digest `aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813`. Both autonomous arms copied the same sealed, unawakened SQLite world with the same 100 imported readable works, terrain, temperature `0.65`, decision interval, timeout, retries and disabled external Archive. No visitor or scripted resident choice occurred. Each arm ran 30 minutes from real awakening, sequentially on the GPU. The only changed settings were `num_ctx` and `num_predict`, verified in every recorded `/api/chat` request. The raw world snapshots, full action exports, request metrics and resource samples remain in private local recovery storage.

| Measure | A: 4,096 / 640 | B: 8,192 / 1,600 |
| --- | ---: | ---: |
| Accepted autonomous decisions | 142 | 201 |
| Journal entries | 54 | 60 |
| Near-duplicate journal themes, lexical overlap ≥0.5 | 15 | 6 |
| Longest same-kind action run | 11 | 13 |
| Distinct books opened | 4 | 21 |
| Page-advance actions | 23 | 49 |
| Movement actions | 3 | 18 |
| Practical craft/plant/collect actions | 0 | 0 |
| Inference/validation errors | 0 | 0 |
| Median prompt tokens | 2,399.5 | 3,081 |
| Maximum prompt tokens | 3,209 | 3,896 |
| Maximum generated tokens | 406 | 189 |
| Mean inference latency | 2.11 s | 2.12 s |
| Maximum observation bytes | 9,702 | 11,852 |
| Sampled total GPU memory, peak | 21,586 MiB | 21,981 MiB |

The fixed observation encoder computes a nominal 7,296-byte budget for A and caps B at 12,000 bytes, below B's calculated 16,704-byte room. Its minimum retained fields can make an observation exceed the nominal budget. B did receive larger prompts, but the 12 KB cap limits use of the additional model context. Neither arm reached its output-token limit. B explored and read more in this pair, but one ordered stochastic pair cannot establish a causal or durable benefit. **Behavioral benefit: BLOCKED pending replicated, counterbalanced trials.** No settings were deployed to the owner world.

The installed experimental configuration was tested separately against stale recent-read, bookmark and active-reading references. All 18 built-in works were absent from browse, exact-title search and direct read; 72 attempted native read/bookmark/next-page actions were rejected. All 100 imported bodies were readable. This statement applies to the disposable experimental configuration, not to the owner's separately installed resident world.

`summary.json` contains derived counts. The two CSV files are text-free action traces with elapsed time, action kind and selected capability only. Full authored content remains private. Raw action CSV SHA-256: A `d68b0520efb63bd6302c7c572c6d84713a16dabe813315b7519361abe4f0621e`, B `a2a47885bff1e3a6b3ad822ae49db320d3d58ed764a8ba3d4ecf69e69f486a8e`. Verified final checkpoint SHA-256: A `f0769312def88ee23b8c0a4bd96be2197a48f45a6e75d33ea4a1988b106ac24f`, B `04b8f2557d20a5d81aefaff715994cf6f8669c900cc0f1b282d4a121c3ea125d`.
