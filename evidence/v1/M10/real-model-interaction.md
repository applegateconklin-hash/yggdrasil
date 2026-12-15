# M10 directed real-model interaction

The Windows tests used local Ollama 0.40.22 with `qwen3.8:27b` and the installed `gpt-oss:20b`. They ran on disposable copies of the [unattended endurance world](cpu-endurance.md). Source revision `d1c0549fcf54916901b5ab0e32dd632608ded413` contains the same backend and browser trees as the endurance run. Installed Chrome ran headless in the observer and visitor checks. [Structured results](real-model-interaction.json).

| Check | Observed |
| --- | --- |
| Resident initiates contact | Qwen chose the greeting at event 24 while the visitor was present. The visitor’s first message followed at event 25. |
| Contextual reply | Qwen’s reply at event 27 linked to that message and referred to the synthetic paper boat named Apricot Finch. |
| Local reading | The visitor used the same object API as the Chrome interface to browse the offline catalog and opened a real passage from the seeded collection. |
| Creative work | A visitor requested a shared document. Qwen selected a terminal write action and the backend committed **Crossing Sketch**, an 884-character shared document, at event 38. A preceding request exceeded the 240-second timeout. |
| Restart and recall | A new backend reopened the entire resident identity and the exact document body. At event 53, a Qwen reply recalled Apricot Finch from the prior visit after a follow-up question that omitted the name. The original communicated memory was independently found within the eight-result retrieval bound. |
| Change the model | The Administrator selected the installed `gpt-oss:20b`. It committed `reflect` at event 56 and subsequent actions under the same resident ID and name. |
| Explicit farewell | The visitor left with a note at event 62 and the avatar was removed. This exercised the departure control after live model interaction. No later resident response was sampled. |
| Safe stop and isolation | Both backends persisted clean stop events. The continuity copy passed SQLite integrity and foreign-key checks. All 106 isolation samples confirmed that installed Genesis was ready on its original process. Every loaded qualification model reported zero VRAM. |

The first driver ended with an incomplete result. Qwen explicitly chose to stay in the Hearth, and the disposable backend was stopped after that outcome. The alternate model also stayed in the Hearth in the continuation. Real-model resident movement remains unobserved in these trials. The separate browser and automated suites verified movement execution.

The two directed stages used a 15% CPU cap, a 32 GiB memory limit and four inference threads on an isolated loopback provider. Vesper’s installed world and provider stayed on their original processes. The published report uses event types, test summaries and a document digest. Raw run data remains in the ignored evidence directory.
