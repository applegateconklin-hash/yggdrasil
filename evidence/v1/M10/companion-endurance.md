# M10 companion-fix endurance

The corrected candidate, `f0b8e1e56d1c38dd69949bac5db5de380af55749`, completed 7,200.000 seconds of unattended local Ollama inference on Windows. The run began on an empty disposable world and used the installed `qwen3.8:27b` model. The backend and browser trees matched at the start and finish. All readings in this report refer to the disposable trial. [Structured endurance results](companion-endurance.json).

The isolated provider used four CPU inference threads under a Windows job capped at 15% of CPU and 32 GiB of committed memory. Its model reported zero VRAM whenever loaded. The installed Genesis world remained ready on its original process in every isolation sample. Aggregate GPU readings in the structured report include the rest of the host. V1 GPU inference performance remains unverified.

| Measurement | Observed |
| --- | ---: |
| Decisions | 37 |
| Committed action counts | adopt 1, awaken 1, browse 3, idle 3, inspect 2, meet_companion 1, move 4, read 4, reflect 18 |
| Failure counts | inference_error 2, internal_error 0, malformed 0, rejected 0 |
| Ecology transitions | 57,568 |
| State samples and largest gap | 241 and 30.016 s |
| Peak backend working set | 35.102 MiB |
| Early-to-late median working-set change | 1.051 MiB |
| Average backend host CPU share | 0.00426% |
| Peak state response | 32.00 ms |
| Peak decoded state size | 25,645 bytes |
| Database growth | 0.0352 MiB/hour |
| Peak WAL | 4,144,752 bytes |
| Loaded CPU-only samples | 480 |
| Minimum available host memory | 71.82 GiB |

The backend saved its final event and stopped cleanly. A fresh backend loaded the same world, resident identity, location and prior stop event. During the live run, Qwen independently adopted and named the garden cat. A separate paused copy reopened and displayed the same cat. [Real adoption](companion-real-adoption.md). SQLite integrity and foreign keys passed. The isolated Ollama process exited after the restart check. There were no visits, messages or owner deliveries during the measurement.

The CPU profile reached its 240-second request deadline 2 times. It later committed another decision for 2 of those timeout events within the measured interval. Ollama recorded 2 corresponding-duration HTTP cancellations. It canceled one additional in-flight request when the measurement ended and the backend shut down. A safe timeout counts as an inference error in the table. [Request recovery](companion-timeout-recovery.json).

At the 30-minute checkpoint, Qwen had committed 10 decisions with no visitors or messages. It chose to walk to the library, and the backend recorded its arrival. The trial used the offline collection. At one hour, the resident had committed 17 decisions with 2 inference errors and no human prompts. [30-minute checkpoint](companion-endurance-checkpoint.json), [one-hour checkpoint](companion-endurance-hour.json).

An earlier independent [1,800-second run](cpu-endurance.md) passed before the companion placement fix. The pre-fix two-hour attempt was stopped when a separate browser test exposed the cat collision defect. The corrected candidate restarted its measurement from zero. [Defect, recovery and exact-candidate regressions](companion-collision.md).
