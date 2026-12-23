# YGG-048A isolated context-capacity qualification

Status: hardware investigation and isolated harness prepared. Live GPU benchmarking has **not started**. Production remains disabled; no installed application, Sable, Vesper or permanent Ollama setting was changed.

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

The owner authorized up to six hours **from actual benchmark launch**, after exclusive GPU availability. At 2026-12-23 12:50–12:53 UTC, primary `ollama ps` was empty and the Brokkr calendar had no conflicting GPU reservation, but `nvidia-smi dmon` repeatedly showed about 20–37% SM activity. The competing GPU workload has not been stopped. The benchmark has not launched, no reservation has been booked, and the authorized clock has not started. The conflict was sent to RIGR. Continue offline preparation and recheck exclusivity before launch.

The exact attempted operation at about 12:54 UTC was `python -m tools.qualify_048a_context evidence/runs/ygg-048a-context-01 --hours 5.9`. It exited before creating its output directory or launching the model: `RuntimeError: GPU compute activity prevents exclusive qualification`, with five GPU samples at 24%, 28%, 24%, 7% and 13% utilization and 5,222–5,299 MiB used. Technical cause: exclusivity could not be established. The owner then reported pausing the Sable simulation and requested a recheck after five minutes if activity remained. At 12:55 UTC, primary Ollama was still empty but six samples were 13%, 15%, 24%, 26%, 12% and 19%; no trial began. Recheck after the requested interval and retain this failed preflight as evidence.

Windows GPU Engine counters at 12:56 UTC attributed about 10–13% 3D and 4.7% video decode utilization to PID 32716, an `msedgewebview2.exe` child configured with `OrcaSlicer\\EBWebView`; Desktop Window Manager also used 3D. This is an observed display workload, not evidence that Sable remained active. It can still affect timing and available memory. No slicer, desktop or other project process was altered.

## Required interpretation

The largest fully GPU-resident context, stable context, everyday and concurrent profiles, high-context profile, response allowance, safety margin, cache quality effect and cognitive quality conclusions remain **unmeasured**. These require actual isolated measurements. In particular, native context 262,144 and advertised VRAM-based defaults do not establish that this model fits or behaves well at those lengths on this host.

The follow-on `tools.qualify_048a_quality` harness is prepared to reuse the same absolute cutoff after the capacity service exits. It places synthetic facts, authored intentions, significance reasons and corrected facts near the beginning, middle and end of progressively longer histories; it records exact prompt tokens, answer grounding, action validity and latency. A final paired-request stage probes queued concurrent-world latency with the isolated service configured for one parallel inference. These are explicit synthetic probes, not behavioral claims about Sable or Vesper. No follow-on GPU trial has run as of this preparation note.
