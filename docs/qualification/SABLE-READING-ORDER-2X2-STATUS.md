# Sable reading-order 2×2 qualification status

## Disposition

**BLOCKED for model-effect conclusions; PASS for the isolated fixture and request-preparation checks.** No application action ordering was changed or installed. No Sable live world was opened or modified.

## Source and fixture

- Candidate branch: `codex/sable-reading-order-2x2`
- Starting commit: `8ecb05a275cb2ba9d9126f51e7df76b93ee38077`
- Prior candidate commit: `3fbaf438d2ade876ae38232845350889be30d874`
- Event-3842 SQLite source: `D:\YGGDRASIL\data\qualification\sable-reading-choices\sable-snapshot.sqlite3`
- Source SHA-256: `bd119a71808db702d24f0355bb38597e10a151e64f93067e204d0c12b241f90c`

The source database is opened read-only and copied into a disposable temporary SQLite database before fixture preparation. The final offline 2×2 evidence is written outside Git under `D:\YGGDRASIL\data\qualification\sable-order-2x2-final-v2\` and `D:\YGGDRASIL\data\qualification\sable-order-2x2-derived-final-v2\`.

Only one independently saved event-3842 SQLite snapshot is available. The adjacent Sable directories contain JSONL request/response evidence, not additional saved-world databases. A second disposable state was therefore derived from the read-only source by executing its currently offered `next_page:library-001-pg-20763` action through the normal validated `Actions.execute` path. It advances the source's current passage by one and records the action as a new event in the disposable copy. This provides two matched state conditions (source and one-step reading continuation), but they share one source history and are not two independent resident histories.

## Fixture checks

The four conditions independently reverse observation-object order and JSON-schema enum order. Every condition retains the same 56 legal action IDs, action wording, and all non-order context. Enum order is reversed inside each actual schema group; group ordering remains unchanged. The offline preparation produced all four cells and no model outcomes.

The existing prior one-factor logs contain 80 decisions per run and use the same snapshot; they do not isolate both order factors. Their recorded latency medians are about 334–336 ms, but they are not evidence for the requested 2×2 effects.

## Request-seed correction

The initial 2×2 driver recorded a seed in its diagnostic structure but did not pass it into Ollama's actual `/api/chat` `options`. The candidate now passes the paired seed to `Ollama.complete`, and the Ollama client forwards it only when an integer seed is configured. A mocked transport test inspects the actual chat payload and verifies this field. This is a qualification-harness correction, not an application action-selection change.

## Verification

- `python -m unittest tests.test_sable_reading_order tests.test_sable_reading_order_analysis tests.test_inference -v`: **12 passed**.
- `python -m unittest discover -s tests -v`: **377 passed, 8 skipped**.
- Offline 2×2 preparation: **4 cells, 56 legal actions each, no inference**.
- Derived-state preparation: **4 cells, 56 legal actions each, no inference**; current passage advanced by one using the validated action engine.
- Model sampling protocol prepared for qualification: **one identical request per seed/cell, no prompt-changing retry; invalid responses and transport errors are counted**.
- Offline public-summary SHA-256 (source state): `3c899b52c09b9aa24b271304ace0b1455f522ade1eff8b5cfbfcf7bd22b565ea`.
- Offline public-summary SHA-256 (one-step derived state): `4c3b9f86a78cb0f9e189be3b40a04cce1d85653a09c3fd32b10e1852617b659a`.

The analyzer at `tools/analyze_sable_order_2x2.py` validates actual captured chat payloads, seed pairing, exact observation order, per-schema-group enum order, same-state wording/context, and consistent model settings. It reports per-cell action counts and paired factor/interactions with deterministic bootstrap intervals. Its tests use synthetic request records only; no synthetic model output is treated as behavioral evidence. The full suite was rerun after these final harness changes.
- Model/GPU trials: **not run**.

## Resource check

At 2026-12-23 20:01:51 PST, passive telemetry reported RTX 4090 utilization **22%** and **4,237 MiB / 24,564 MiB** in use. A fresh sample at **20:24:02 PST** reported **33%** and **3,971 MiB / 24,564 MiB**. `ollama ps` showed no resident model at either sample. Windows GPU process enumeration returned four compute PIDs with insufficient permissions to identify their owners. The second sample exceeded the existing 25% quiet-baseline limit. A YGGDRASIL world service and standalone Test Lab backend were also present; neither was touched. The owner primary and Brokkr Operations calendars were clear for 20:00–21:00 PST, but calendar availability does not establish GPU availability or reserve a current-hour block.

No inference was started because the fresh GPU sample was 33%, four process owners were unknown, and no current-hour resource reservation/acknowledgment was received. RIGR was updated that only one source history is available and that the second state is derived by a legal reading action. Until a resource window is cleared, there are no `read_unread`, `next_page`, total-reading, other-action, or invalid-response outcome counts for the new 2×2.

## Recommendation

**No application change.** The two fixture states prove the factors can be independently manipulated across the original event-3842 observation and a one-step reading continuation, without changing legal choices within either state. No 2×2 model outcomes have been qualified. Keep the current resident action presentation unchanged. Resume only after a current GPU-hour reservation is confirmed and process ownership/resource clearance is established. Any results should be described as two related states from one source history, not independent resident histories.
