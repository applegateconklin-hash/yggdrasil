# Genesis qualification

The release source tested on Windows 11 was `b911eb63a9ab669a34f5fc68140fdd5ae8578147`. The evidence commit adds this qualification record and operational documentation. The runtime source is identical to that revision.

## Results

| Mandatory gates | Observed result |
| --- | --- |
| Windows launch and a visible world | The Windows CMD launcher started the production server. Installed Chrome rendered the live Canvas map, active status and actual model-selected name. [Live run](records/live-release.json), [observer screenshot](screenshots/live-observer.png) |
| Visitor entry, navigation and object use | Chrome entered as Rigr and walked with the arrow keys from South Gate to The Hearth. Visitor reads and terminal actions returned archive text and shared creations. A separate live-model run used the archive shelves in The Archive. [Browser run](records/browser-summary.json), [reading screenshot](screenshots/reading.png) |
| Real activation and independent actions | Qwen chose the name Sable. The backend accepted three additional inhabitant actions after Chrome closed and before Rigr entered. Sable reached Birch Crossing and later returned to The Hearth over accepted routes. [Live run](records/live-release.json) |
| Archive and virtual computer | The local archive returned eight titles and actual reading content. Sable created and shared the 159-character document *Crossing Sketch* at the home terminal. The body was identical after restart. [Live run](records/live-release.json) |
| Conversation from each participant and memory influence | Sable greeted Rigr before Rigr sent a message, replied contextually to Rigr, then recalled the fictional boat name “Apricot Finch” from the previous visit after a process restart. [Contact screenshot](screenshots/live-visitor-contact.png), [restart screenshot](screenshots/live-after-restart.png) |
| Identity, world, artifacts and recovery | Restart preserved Sable’s identity, location and creations. A controlled abrupt-exit fixture recovered committed identity and a document, rolled back an interrupted mutation and passed SQLite integrity checks. [Live run](records/live-release.json), [crash recovery](records/crash-recovery.json) |
| Administration | Pause, resume, single-step and snapshot save were exercised through the production API and browser. Deterministic tests restored a snapshot and its pre-restore backup. [Administrator screenshot](screenshots/administrator.png), [unit results](records/unit-tests.txt) |
| Model switch | The running world switched from `qwen3.8:27b` to the installed `gpt-oss:20b`. GPT-OSS reopened *Crossing Sketch* with the same inhabitant ID and name. Its first attempt proposed an invalid action, which the server rejected before retrying successfully. [Live run](records/live-release.json) |
| Bounds, host isolation, malformed output and model loss | Tests cover travel bounds, origin validation, duplicate delivery, malformed output, inaccessible objects, disallowed capabilities and refusal to generate without a local weight manifest. A real loopback connection refusal left the backend online with a diagnostic and timed backoff. [Unit results](records/unit-tests.txt), [unavailable endpoint](records/unavailable-summary.json) |
| Shutdown | The production backend stopped via the administrator endpoint. The final event was a clean stop and SQLite reported `ok`. The test launcher returned exit code 0 on the unavailable-endpoint case. [Live server log](records/live-release-server.log), [unattended summary](records/unattended-summary.json) |

The deterministic suite passed all **18** tests. Chrome browser checks passed at 1440 × 1000 and 390 × 844, including the independent backend, controls and narrow layout. Chrome fixture screenshots use deterministic cognition. The live screenshots were captured with real Qwen inference. [Browser report](records/browser-summary.json), [small-screen screenshot](screenshots/small-screen.png).

The first release-candidate integration run missed the boat name after restart and its screenshot check matched two headings. The corrected release prioritizes the pending visitor question in memory retrieval and selects the page’s level-one heading in that screenshot check. The full live sequence passed on the next run. [First attempt](records/live-first-attempt.json), [release retest](records/live-release.json).

## Unattended inference

The 30-minute run used the first autonomous runtime commit, `8c77b8a5d3228ec07d95ea4e932febd32f7032fe`. It ran for **1,800.22 seconds** on `qwen3.8:27b`. Vesper committed **97** decisions with **0** rejections and **0** errors. This included one awakening, 23 reading actions, 14 catalog browses, 30 journal entries, one terminal document, two inspections, 21 idle actions and five rests. Vesper stayed at The Hearth. No visitor or administrator changed the world before shutdown. The early runner recorded the checkout at exit, so the summary records both the launch revision and the later checkout revision. The manifest, map and recall changes were qualified on the release revision independently. [Run summary](records/unattended-summary.json), [event log](records/unattended-events.json).

Across 61 samples the RTX 4090 reported 24,564 MiB total VRAM. Total device usage ranged from 21,631 to 22,081 MiB while Qwen was loaded, with temperatures of 38–54 °C across the run. Ollama reported 100% GPU allocation for Qwen when active. The median accepted output rate derived from Ollama’s generation counters was 79.46 tokens per second. These samples include other desktop GPU use. [Resource samples](records/unattended-samples.jsonl).

The exact release revision also ran unattended for **180.23 seconds**, with **13** committed Qwen decisions, **0** rejections, **0** errors and a successful integrity check. In this fresh world, Cael chose a name and walked from The Hearth to The Archive without a visitor, then browsed and read there. [Release smoke summary](records/release-smoke-summary.json), [release smoke events](records/release-smoke-events.json), [release resource samples](records/release-smoke-samples.jsonl).

## Limits and next assignment

The tested world has one inhabitant and one owner-controlled visitor. The long run showed repeated reading and journaling and no movement for Vesper. Later real-model tests observed movement, conversation and artifact creation with Sable. Memory recall remains bounded and model behavior can vary. Authored dialogue can include imaginative details alongside the separately recorded world events.

All mandatory acceptance gates were exercised. Generation with the installed `gpt-oss:120b`, browsers other than Windows Chrome, long-running retention quality and multi-inhabitant behavior were outside this qualification.

For the next assignment, run comparative multi-hour trials on the supported locally installed models and measure behavioral variety, recovery, and recall as the world accumulates projects and memories. Use those observations to choose the next memory and artifact improvements.
