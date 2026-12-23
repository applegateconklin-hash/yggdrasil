# YGG-048A isolated context-capacity qualification

Status: isolated GPU capacity and cache sweeps complete; matched cognitive quality and follow-on diagnostics are running. Production remains disabled; no installed application, Sable, Vesper or permanent Ollama setting was changed.

## Installed model and host

The installed `qwen3.8:27b` digest is `aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813`. Local `/api/show` reports GGUF `qwen35`, 27,320,697,856 parameters, `Q4_K_M` weights, native context 262,144, 65 blocks, 24 attention heads and four KV heads. The architecture mixes full attention (every fourth block) with recurrent state and includes a draft layer and vision projector. Installed Ollama reports version 0.40.24. The host reports an RTX 4090 with 24,564 MiB VRAM, i7-14700K (20 cores, 28 logical processors), and 128 GiB RAM. These are metadata and inventory findings, **not demonstrated usable context lengths**.

The preserved 4,096-token isolated-service log under `evidence/runs/ygg-048-live-01/service-000/ollama.log` reports all 66 model layers on CUDA, 15,339.44 MiB model buffer, 682.03 MiB host model buffer, 256 MiB main f16 KV cache across 16 full-attention layers, 16 MiB draft KV, 166.59 MiB recurrent state, and 136.06 MiB CUDA compute buffer. Flash Attention was enabled. At this context, the main f16 cache scales at about 64 KiB/token; this extrapolation excludes draft/cache alignment, compute, projector, allocator and concurrent workload overhead. It is not a substitute for direct measurements.

## Application restrictions at benchmark launch

| Area | Current behavior |
| --- | --- |
| Resident default | `yggdrasil/store.py` and `world_manager.py`: 4,096 context, 640 response tokens. |
| Resident config | `simulation.py`: context 4,096–8,192, response 192–1,600. |
| Test Lab | `test_lab.py`: context 1,024–32,768, response 64–4,096. |
| Provider request | `inference.py`: explicit `num_ctx` and `num_predict`; structured action schema is sent with each request. |
| Observation | Source commit `e474ab9` used byte cap `min(12000,max(4300,3*(context-tokens-1024)))`; enabled cognition subtracts fixed guidance and framing bytes. Optional sections, histories, reading body, offers and immediate journal are shortened in stages. It can still raise `ObservationBudgetExceeded`. Later candidate `.2` development changes are tracked separately. |
| Retrieval | At most two prospective intentions and two associations exposed per decision; 128 active prospective and 256 active associations. |
| Concurrency | Shared inference broker serializes resident inference. Isolated qualification service sets one parallel request and one loaded model. Ollama can allocate additional context for parallel requests. |

The first historical 4,096/640 default appears in commit `8490caf`; no rationale is documented there. The local application setting overrides the provider default. [Ollama's context documentation](https://docs.ollama.com/context-length) currently lists a 32k default for a 24–48 GiB device, but the application still requests 4,096. [Ollama's FAQ](https://docs.ollama.com/faq) documents API `num_ctx`, Flash Attention and isolated-server KV types `f16`, `q8_0`, and `q4_0`; these are candidates for measurement, not recommended production settings yet.

## Benchmark design and authorization

`python -m tools.qualify_048a_context <new-private-output> --hours 5.9` launches a separate loopback Ollama service with local installed weights and synthetic YGG-048 wire fixtures. It records actual UTC startup and absolute cutoff before model loading, and uses that cutoff for all requests. It rejects a loaded primary model or sustained GPU utilization above 12% before launch. Context targets are 4,096, 8,192, 12,288, 16,384, 24,576, 32,768 and 65,536. Short, ordinary and extended-journal requests target 25%, 50%, 75% and 90% input occupancy after a two-request token calibration. The wire log retains exact requests, responses and Ollama token/duration counters; status records GPU and host RAM samples, loaded model placement, KV log allocation, response allowance and failure. Cache type and Flash Attention overrides apply only to the separate service. Dry-run and Python compilation passed; there is no live performance result from this harness yet.

The owner authorized up to six hours **from actual benchmark launch**, after exclusive GPU availability. At 2026-12-23 12:50–12:53 UTC, primary `ollama ps` was empty and the Brokkr calendar had no conflicting GPU reservation, but `nvidia-smi dmon` repeatedly showed about 20–37% SM activity. That initial preflight failed and was reported to RIGR. The owner then reported pausing Sable. Windows GPU Engine counters identified the residual display/video workload, with no active compute/CUDA engine at the later launch. Primary Ollama was empty. A private transparent Brokkr reservation covers 13:00–19:00 UTC. The isolated harness began at **2026-12-23T13:00:19.213066Z**, with absolute request cutoff **2026-12-23T18:54:19.213066Z**. The recorded launch baseline was 4,843 MiB GPU memory and 5% utilization. This reservation is for qualification only and does not authorize production activation.

The exact attempted operation at about 12:54 UTC was `python -m tools.qualify_048a_context evidence/runs/ygg-048a-context-01 --hours 5.9`. It exited before creating its output directory or launching the model: `RuntimeError: GPU compute activity prevents exclusive qualification`, with five GPU samples at 24%, 28%, 24%, 7% and 13% utilization and 5,222–5,299 MiB used. Technical cause: exclusivity could not be established. The owner then reported pausing the Sable simulation and requested a recheck after five minutes if activity remained. At 12:55 UTC, primary Ollama was still empty but six samples were 13%, 15%, 24%, 26%, 12% and 19%; no trial began. Recheck after the requested interval and retain this failed preflight as evidence.

Windows GPU Engine counters at 12:56 UTC attributed about 10–13% 3D and 4.7% video decode utilization to PID 32716, an `msedgewebview2.exe` child configured with `OrcaSlicer\\EBWebView`; Desktop Window Manager also used 3D. This is an observed display workload, not evidence that Sable remained active. It can still affect timing and available memory. No slicer, desktop or other project process was altered.

## Measured capacity and cache behavior

All three sweeps loaded every tested model configuration fully on GPU (`/api/ps` reported `size_vram=size` and the configured `context_length`). The Ollama logs show zero completed-request truncations. Across 84 f16 requests, 83 completed; the 32K ordinary request at 90% occupancy hit the harness's 120-second socket timeout while prompt processing continued, with no CUDA allocation error. All 36 Q8 and all 36 Q4 cache requests completed. At 90% target occupancy, the actual reported input reached about 91–92% of the input window; the 65K requests reported 59,656–59,681 prompt tokens with a 640-token response reservation. No response in these sweeps reached the 640-token allowance.

| Context | Main KV f16 / Q8 / Q4 MiB | Peak total VRAM f16 / Q8 / Q4 MiB | Ordinary median latency f16 / Q8 / Q4 s |
| --- | --- | --- | --- |
| 4K | 256 / — / — | 22,376 / — / — | 3.1 / — / — |
| 8K | 512 / — / — | 22,410 / — / — | 4.7 / — / — |
| 12K | 768 / — / — | 22,388 / — / — | 28.0 / — / — |
| 16K | 1,024 / 544 / 288 | 22,510 / 20,139 / 19,629 | 37.9 / 4.7 / 4.2 |
| 24K | 1,536 / — / — | 22,689 / — / — | 58.3 / — / — |
| 32K | 2,048 / 1,088 / 576 | 22,858 / 20,600 / 20,310 | 72.5 plus one timeout / 8.7 / 8.7 |
| 65K | 4,096 / 2,176 / 1,152 | 23,131 / 22,175 / 21,146 | 18.2 / 19.4 / 19.4 |

The main KV numbers come from the runner log; its draft cache remains f16 and adds 4 MiB per 1K context tokens. Q8 saves about 47% and Q4 about 72% of main KV allocation relative to f16. These are cache-size comparisons, not established cognition-quality comparisons. System VRAM peaks do not equal the sum of model and cache allocations because other Windows GPU processes and allocation residency change. In particular, f16 at 65K was faster than f16 at 12–32K in this one ordered sweep despite a larger reported KV allocation. This anomaly needs a repeat under measured Windows shared-memory conditions; it is not a basis to choose 65K for production.

The raw wire, status and runner logs are retained privately under `evidence/runs/ygg-048a-context-01`, `...-q8-01`, and `...-q4-01`; each has a machine-generated `analysis.json`. The f16 log shows 16 full-attention KV layers, recurrent state of 166.59 MiB and Flash Attention enabled. The native 262,144-token model limit was not attempted. A maximum fully GPU-resident context above 65,536 remains unmeasured.

## Required interpretation

The largest fully GPU-resident **tested** context is 65,536. Stable, everyday and concurrent profiles, high-context recommendation, response allowance, safety margin, cache quality effect and cognitive quality conclusions remain pending the matched quality, fixed-input, shared-memory and concurrency follow-ons. In particular, native context 262,144 and advertised VRAM-based defaults do not establish that this model fits or behaves well at those lengths on this host.

The `tools.qualify_048a_quality` harness is now running within the same absolute cutoff. It places synthetic facts, authored intentions, significance reasons and corrected facts near the beginning, middle and end of progressively longer histories; it records reported prompt tokens, answer grounding, action validity and latency. A final paired-request stage probes queued concurrent-world latency with the isolated service configured for one parallel inference. These are explicit synthetic probes, not behavioral claims about Sable or Vesper.
