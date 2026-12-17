# MIMIR CPU opportunity qualification — December 17, 2026

**Disposition: BLOCKED.** The four-hour, CPU-only window did not support four counterbalanced 50-decision arms. No behavioral comparison or production activation resulted.

## Scope and preservation

The comparison was to use the single cognition implementation at `5ef0f5ed64d0456c6690ea1771896e1e3a046821`, changing only `opportunities_enabled` within each matched pair. The original production release remained a separate reference. The runner created two synthetic fixtures and verified a byte-identical checkpoint copy at arm start. It used no owner world, desktop input, GPU inference, or production configuration change. The original Ollama service was still running as PID 17632 after cleanup; no isolated Ollama or Python trial process remained. No YGGDRASIL production backend was observed in the final process inventory, and none was started or stopped here.

The hard window was 13:34:32–17:34:32 UTC. Each run reserved 15 minutes for cleanup. Isolated Ollama ran below normal process priority in a Windows Job Object with a CPU cap and 32 GiB memory cap, bound to a random loopback port, with cloud access disabled and GPU devices masked. Ollama reported a CPU compute device and launched Qwen with `-ngl 0`. A separate CPU-only `/api/ps` probe confirmed **`size_vram_bytes: 0`**; its raw JSON SHA-256 is `417b1fe41f50a4bfb6b85c6f90dc14f6d67f11e1df46e3a5dc86d7f2ad453bb5`. The probe used a one-token output limit solely to check residency and prompt overhead; it was not an action trial.

Installed model: `qwen3.8:27b`, digest `aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813`; Ollama `0.40.23`. Every recorded preflight action request specified `think=false`, context 4,096, output limit 640, temperature 0.65, `num_gpu=0`, and the profile's thread count. The separate prompt probe measured 1,460 tokens with projection off and 1,673 on, a **213-token** increase for 32 offered actions. This corroborates the prior approximate 214-token Hearth result; it does not measure attention effects.

## Actual preflight and arm result

Each profile made three real Qwen-selected decisions on a disposable journal fixture. The median was used *before* starting the 200-decision primary comparison. Available time excludes the 15-minute cleanup reserve.

| Threads / job CPU cap | Request latency, seconds | Median | Estimated first four arms | Time available | Result |
| --- | --- | ---: | ---: | ---: | --- |
| 8 / 25% | 76.7, 69.0, 114.2 | 76.7 s | 255.8 min | 211.2 min | Stopped before arms |
| 12 / 45% | 64.8, 56.5, 97.8 | 64.8 s | 216.0 min | 206.6 min | Stopped before arms |
| 16 / 55% | 60.4, 53.4, 89.4 | 60.4 s | 201.4 min | 202.4 min | Attempted; **zero accepted actions** |
| 20 / 65% | 58.0, 74.9, 81.6 | 74.9 s | 249.8 min | 195.8 min | Stopped before arms |

The narrow 16-thread gate left approximately one minute of estimated slack. Its first arm exposed a harness defect: stopping the preflight simulation permanently cancels its Ollama client, which the runner reused. Forty-six immediate `Local generation is occupied or stopping` errors followed; simulated time reached its cutoff with **zero accepted actions**. The trace was preserved. Commit `0da34eda4a7d4fd98e3da19abbf0178f80d86b0e` gives each disposable simulation a fresh client and adds a lifecycle regression check. The final 20-thread preflight ran with that correction and stopped before arms on measured latency. A separate intermittent millisecond-boundary failure in controlled simulation was reproduced, corrected in `fda9ec80486e63181c173e2cb16261fcc7936398`, and covered by a deterministic test. Neither correction was deployed to production.

Preflight action sequences after fixture setup were `browse → read → reflect` at 8, 12 and 16 threads, and `read → reflect → reflect` at 20 threads. These three-decision samples are **not** behavioral evidence for or against opportunity projection. There are **zero completed trial arms, zero accepted arm decisions, and no second-fixture result**. Thematic repetition, exploration, environmental interaction, reading progression, intention continuity and comparative inference performance remain unqualified.

## Regression and evidence

The final complete CPU regression command `python -m unittest discover -s tests -q` passed **117 tests in 51.985 seconds**. An earlier 116-test full run exposed the controlled-clock boundary issue; the final 117-test run passed after the fix. No GPU qualification was launched.

Sanitized per-request options, token counts, timings, actions, result states and manifest hashes are in [the evidence JSON](evidence/mimir-cpu-opportunity-20261217.json). Complete raw requests, disposable databases, Ollama logs, statuses and SHA-256 manifests remain in the private owner data directory:

- `D:/YGGDRASIL/data/qualification/mimir-cpu-opportunity-20261217` — manifest `48cf126adf1579fd3c6cd919717dbf13d2d6463c50ad3465f34ead118e4bf2bd`
- `D:/YGGDRASIL/data/qualification/mimir-cpu-opportunity-20261217-adjusted` — manifest `ce6b8d4fb1740c73719cbe5ecf23fcecf557b1ae11dbd3930b47d63171771d6d`
- `D:/YGGDRASIL/data/qualification/mimir-cpu-opportunity-20261217-16thread` — manifest `264c3ab87b0f49fbfd37b8296c73877e9980b59cd2ee74841d14b1dadfdb597a`
- `D:/YGGDRASIL/data/qualification/mimir-cpu-opportunity-20261217-20thread` — manifest `d64a62157db9f2a7bbe542b36e731518097b271ec478508ec5a5a70028d35c02`

All 42 raw files covered by these manifests were rehashed successfully with zero mismatches. The private raw traces are intentionally outside Git because they include full model-visible prompts and local installation paths. The published JSON contains the actual request configuration and metrics without private world content.

## Qualification consequence

Opportunity projection remains **unqualified for behavioral benefit**. The 16-thread median alone predicts about 6 hours 43 minutes for eight arms, before setup, variance and recovery margin. The 20-thread profile was slower on this sample. A future four-hour CPU window under the same 50-decision arm design is not a defensible plan. Any longer CPU window or GPU comparison needs a new, explicit authorization and a fresh resource check. Production remains unchanged.
