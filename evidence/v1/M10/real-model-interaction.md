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

The first driver ended with an incomplete result. Qwen explicitly chose to stay in the Hearth, and the disposable backend was stopped after that outcome. The alternate model also stayed in the Hearth in that continuation. The later fresh-world run below recorded a successful model-selected route.

The two directed stages used a 15% CPU cap, a 32 GiB memory limit and four inference threads on an isolated loopback provider. Vesper’s installed world and provider stayed on their original processes. The published report uses event types, test summaries and a document digest. Raw run data remains in the ignored evidence directory.

## Directed Internet Archive follow-up

A separate copy of the endurance world started with an empty Archive catalog. Administrator controls enabled online discovery and hid the offline catalog for this fixture. A synthetic visitor invited the resident to choose any public book and read a passage. In 398.58 seconds, GPT-OSS committed eight decisions. The resident named *The Story of the Heavens* in a reply and continued with conversation and journal actions. The Archive queue received zero jobs and the reader recorded zero passages. [Structured results](real-model-archive.json).

A read-only snapshot of the disposable test world verified what the resident could see at the Hearth. The normal observation included the `ia_search` choice, its `topic` instruction and 27 public searches, including one for the named title. The action also appeared in the validated output schema.

This initial run left real-model Archive retrieval unverified on the V1 candidate. The unchanged Archive connector and reader independently retrieved verified public text in the earlier live HTTPS run with deterministic cognition. A separate [real Qwen directed Archive test](../INTERNET-ARCHIVE-001/README.md) passed on the installed Genesis-compatible release. Spontaneous Archive selection remains unobserved.

The disposable backend stopped cleanly and SQLite passed integrity and foreign-key checks. All 27 isolation samples found Genesis ready on its original process. Each of the 26 samples with loaded qualification weights reported zero model VRAM.

## Fresh-world travel, departure and online search

GPT-OSS named a fresh disposable resident Liora and chose to reflect before any visitor arrived. A visitor then invited the resident to walk to the Archive. The model selected the move at event 15. The backend recorded arrival at event 18 after 32 distinct moving ticks in 33 samples along a seven-waypoint route. Installed Chrome followed the resident to the actual Archive location. [Events and measurements](real-model-travel.json), [resident at the Archive](real-model-resident-at-library.png).

At the Archive, the visitor asked a question, waited for live inference to begin, then left with a note. Repeating the farewell returned the original departure event, and the visitor avatar cleared while inference was still busy. The departed question received no stale reply. The relationship record stayed the same, and the resident continued with two real reflections. It did not choose the optional farewell reply in those two decisions.

With online discovery enabled and the offline catalog hidden on this fixture, a return visit invited the resident to choose an actual search. GPT-OSS chose astronomy and the Archive returned 11 records with public rights declarations. Four later searches replayed the same cached result. This 675.203-second trial reached its wall-clock limit before the model chose an eligibility check or opened a passage. All 45 isolation samples found installed Genesis ready on its original process. Loaded qualification weights reported zero model VRAM. The disposable world stopped cleanly with SQLite integrity and foreign keys verified.

## Directed reading and offline replay

A copy made through a read-only connection to Liora’s stopped disposable world reopened the same 11 results. The checkout at `11033f4a3d51ad82e9817c3df9b319fdfa0c99ff` contained pending evidence edits and the backend and browser trees matched exactly. A synthetic visitor gave a separate invitation at each stage. GPT-OSS chose the book and the actual program actions. In 578.015 seconds it inspected two items. The first failed eligibility because it lacked an eligible plain-text file. The second passed the rights and file checks, then the model fetched the text at event 79 and opened passage 1 of 754 at event 85. [Structured run](real-model-archive-reading.json), [Chrome reader](real-model-archive-reader.png), [Internet Archive source](https://archive.org/details/bub_gb_H9MzAQAAIAAJ).

The exact 1,205-byte passage matched the recorded SHA-256. A separate restart with Archive discovery disabled reopened it through the reader API with the same resident, source, section and digest. The model’s normal observation also exposed the same cached passage and the following-page action. The ineligible result offered neither retrieval nor reading actions. [Structured run and offline verification](real-model-archive-reading.json).

All 39 isolation samples found owner Genesis ready on its original process. Each of the 38 loaded-model samples reported zero qualification VRAM. Both disposable databases passed integrity and clean-stop checks. These are directed capability results. Spontaneous online reading remains unobserved.
