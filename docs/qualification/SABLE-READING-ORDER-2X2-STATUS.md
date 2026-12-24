# Sable reading-order 2×2 qualification status

## Disposition

**BLOCKED for model-effect conclusions; PASS for the isolated fixture and request-preparation checks.** No application action ordering was changed or installed. No Sable live world was opened or modified.

## Source and fixture

- Candidate branch: `codex/sable-reading-order-2x2`
- Starting commit: `8ecb05a275cb2ba9d9126f51e7df76b93ee38077`
- Prior candidate commit: `3fbaf438d2ade876ae38232845350889be30d874`
- Event-3842 SQLite source: `D:\YGGDRASIL\data\qualification\sable-reading-choices\sable-snapshot.sqlite3`
- Source SHA-256: `bd119a71808db702d24f0355bb38597e10a151e64f93067e204d0c12b241f90c`

The source database is opened read-only and copied into a disposable temporary SQLite database before fixture preparation. Final no-inference run preparation is written outside Git under `D:\YGGDRASIL\data\qualification\sable-order-2x2-runprep-source-v4\`, `D:\YGGDRASIL\data\qualification\sable-order-2x2-runprep-next-v4\`, and `D:\YGGDRASIL\data\qualification\sable-order-2x2-runprep-other-book-v4\`.

Only one independently saved event-3842 SQLite snapshot is available. The adjacent Sable directories contain JSONL request/response evidence, not additional saved-world databases. Two additional disposable states were derived from the read-only source using currently offered actions through the normal validated `Actions.execute` path: `next_page:library-001-pg-20763` (advances the passage by one) and `read:library-001-pg-41668` (opens another local book). Both changes and their resulting events exist only in temporary disposable copies. These three states share one source history and are not three independent resident histories.

## Fixture checks

The four conditions independently reverse observation-object order and JSON-schema enum order. Every condition retains the same 56 legal action IDs, action wording, and all non-order context within each state. Enum order is reversed inside each actual schema group; group ordering remains unchanged. Offline prep verifies eight matched seed blocks per state and rotates the order of the four cells evenly, with offsets 0, 1 and 2 across the three states. The resulting 96 requests are preparation records only; no model outcomes exist.

The existing prior one-factor logs contain 80 decisions per run and use the same snapshot; they do not isolate both order factors. Their recorded latency medians are about 334–336 ms, but they are not evidence for the requested 2×2 effects.

## Request-seed correction

The initial 2×2 driver recorded a seed in its diagnostic structure but did not pass it into Ollama's actual `/api/chat` `options`. The candidate now passes the paired seed to `Ollama.complete`, and the Ollama client forwards it only when an integer seed is configured. A mocked transport test inspects the actual chat payload and verifies this field. This is a qualification-harness correction, not an application action-selection change.

## Verification

- Focused Sable fixture and analysis tests: **8 passed** after seed-cluster handling.
- Full CPU suite: **379 passed, 8 skipped, 0 failed** in 195.3 seconds after seed-cluster handling.
- Offline prep: **3 states × 4 cells × 8 matched seeds = 96 request records, no inference; 56 legal actions per cell**.
- Model sampling protocol prepared for qualification: **one identical request per seed/cell, no prompt-changing retry; invalid responses and transport errors are counted**.
- Offline public-summary SHA-256 (source state, offset 0): `743cfd537ab44def43e4141278977ec8da6988c2b6bf992d9ba26f70b3b4ab0a`.
- Offline public-summary SHA-256 (one-page continuation, offset 1): `5ad79806cd8000b6cb2e33f0058c1befffdb7ff0c519d834b17303e018cfa933`.
- Offline public-summary SHA-256 (other book opened, offset 2): `15e93824101ea03215529f010039910589b734b4863787376ee7a106e11a5b3f`.

The analyzer at `tools/analyze_sable_order_2x2.py` validates actual captured chat payloads, seed pairing, exact observation order, per-schema-group enum order, same-state wording/context, consistent model settings, and the recorded interleaved execution sequence. It reports per-cell action counts and paired factor/interactions with deterministic bootstrap intervals. Because seeds are reused across related states, it first averages each seed's contrasts across states and bootstraps seed clusters; state/seed rows are not treated as independent observations. Its tests use synthetic request records only; no synthetic model output is treated as behavioral evidence.
- Model/GPU trials: **not run**.

## Resource check

At 2026-12-23 20:01:51 PST, passive telemetry reported RTX 4090 utilization **22%** and **4,237 MiB / 24,564 MiB** in use. Samples at **20:24:02**, **20:35:43**, and **20:37:43 PST** reported **33% / 3,971 MiB**, **32% / 4,216 MiB**, and **33% / 4,231 MiB**, respectively. A later sample at **20:44:02 PST** briefly read 14%, followed by 17% at **20:44:30**; this was not stable clearance. The authoritative read-only `stable_gpu_baseline()` probe then failed closed at **33% utilization**, with **20,156 MiB free of 24,564 MiB** (minimum 18,432 MiB), before any model/service check. At **20:46:04 PST**, telemetry was still **29% / 4,459 MiB**. Separate `ollama ps` checks showed no resident model. Process identities were resolved, including `dwm.exe`, `GCC.exe`, `GBT_DL_LIB.exe`, and `IntelGraphicsSoftware.Overlay.exe`; visible desktop processes included browsers, OrcaSlicer and Video.UI, and several paths were unavailable. No process was stopped or changed. Samples above the existing 25% quiet-baseline limit are not clear. A YGGDRASIL world service and standalone Test Lab backend were also present; neither was touched. The owner primary and Brokkr Operations calendars were clear for both 20:00–21:00 and 21:00–22:00 PST when checked at 20:37; calendar availability does not establish GPU availability or reserve a current-hour block.

No inference was started because the latest GPU sample was 29%, the stable baseline refused at 33%, and no current-hour resource reservation/acknowledgment was received. RIGR was updated with the probe refusal and process identities. Until a resource window is cleared, there are no `read_unread`, `next_page`, total-reading, other-action, or invalid-response outcome counts for the new 2×2.

### Current-hour recheck, 2026-12-23

A private Brokkr Operations reservation was created for 20:52–21:00 PST; a calendar readback confirmed the event and the owner primary calendar had no overlapping event. A fresh authoritative `stable_gpu_baseline()` probe passed shortly before 20:54 PST: RTX 4090 utilization was 20%, 4,285 MiB used / 20,279 MiB free of 24,564 MiB, with three stable samples. No process was stopped. At 20:54:43 PST, the harness's no-new-decision boundary (125 seconds before the 21:00 reservation end) was only 42 seconds away. That did not leave enough time to run all 96 matched requests and retain the planned restoration margin. No model inference or trial request was launched. The unused reservation was quietly deleted and a bounded calendar search confirmed it was gone. This is a time-window deferral after a passing preflight, not a GPU-resource refusal; it produced no behavioral outcomes and does not change the recommendation below.

## Recommendation

**No application change.** The three related disposable states prove the factors can be independently manipulated across the original event-3842 observation, a one-page continuation, and another opened book, without changing legal choices within any state. No 2×2 model outcomes have been qualified. Keep the current resident action presentation unchanged. Resume only after a current GPU-hour reservation is confirmed and resource clearance is established. Any results must be described as three related states from one source history, not independent resident histories.
