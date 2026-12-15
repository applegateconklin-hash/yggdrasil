# M10 real Ollama CPU endurance

The unattended run completed **1,800.000 seconds** on Windows with the installed Qwen model `qwen3.8:27b` and Ollama 0.40.22. The exact runtime was `d1fb125691a313745533b1ec62f4c4c2689a9fbc`. The checkout was clean at both endpoints of the run. Backend tree `1d82131b7d1aaa1496dad9103f3a5df8d0cb5d68`. Web tree `0ab14994c42509e27f0e2ece0925c98674ba1527`. [Structured evidence](cpu-endurance.json).

The installed Genesis world continued on its original process. The test used a separate loopback Ollama process, an empty disposable world, and no visitors or messages. The CPU service verified local weights and reported zero model VRAM in all 120 samples with weights loaded. A Windows job capped its process tree at 15% of CPU and 32 GiB of committed memory. The fixture used four inference threads and a 240-second decision timeout. Context and generation budgets retained their defaults. The trial used the offline library.

The disposable resident independently chose the display name Vesper, wrote seven journal entries and read twice. The installed Genesis resident shared that display name and stayed in its separate world. There were ten committed decisions, zero rejected actions, zero malformed responses and zero inference or internal errors. The ecology recorded 15,720 transitions.

| Measurement | Observed |
| --- | ---: |
| World-state samples | 61 |
| Largest sample gap | 30.016 s |
| Peak state response time | 32.0 ms |
| Peak decoded state payload | 17,157 bytes |
| Ollama prompt and generation tokens | 18,645 and 946 |
| Peak backend working set | 34.781 MiB |
| Average backend share of host CPU, excluding Ollama | 0.0049% |
| Database start and finish | 327,680 and 335,872 bytes |
| Peak SQLite WAL | 4,136,512 bytes |
| Minimum available host memory during isolation sampling | 73.33 GiB |

The backend recorded a clean stop at event 14. SQLite returned integrity `ok` and zero foreign-key failures. Restart used a new backend process and recovered the same world, resident, location and prior stop event. The isolated Ollama process exited after qualification.

The earlier CPU pilot confirmed a real installed-model response and zero model VRAM. The first unattended attempt used automatic thread selection and the 120-second default timeout. Its first model request timed out before awakening. It was stopped through the isolated Administrator endpoint and excluded from the 1,800 seconds. The new attempt began at zero.

This establishes unattended real-Ollama inference under a CPU-only profile. A separate [directed interaction trial](real-model-interaction.md) records model-initiated contact, document creation, restart recall and a model switch. GPU performance for the V1 candidate, actual Android WATCHTOWER and physical audio listening remain open. [Ollama GPU selection](https://docs.ollama.com/gpu), [Ollama model residency reporting](https://docs.ollama.com/api/ps).
