# Sable reading-order 2×2 qualification status

## Disposition

**BLOCKED for model-effect conclusions; PASS for the isolated fixture and request-preparation checks.** No application action ordering was changed or installed. No Sable live world was opened or modified.

## Source and fixture

- Candidate branch: `codex/sable-reading-order-2x2`
- Starting commit: `8ecb05a275cb2ba9d9126f51e7df76b93ee38077`
- Prior candidate commit: `3fbaf438d2ade876ae38232845350889be30d874`
- Event-3842 SQLite source: `D:\YGGDRASIL\data\qualification\sable-reading-choices\sable-snapshot.sqlite3`
- Source SHA-256: `bd119a71808db702d24f0355bb38597e10a151e64f93067e204d0c12b241f90c`

The source database is opened read-only and copied into a disposable temporary SQLite database before fixture preparation. The offline 2×2 evidence is written outside Git under `D:\YGGDRASIL\data\qualification\sable-order-2x2-offline-final\`.

Only one event-3842 SQLite snapshot is available. The adjacent Sable directories contain JSONL request/response evidence, not additional saved-world databases. Independent copies of the same snapshot would not count as multiple source states, so no multi-state claim is made.

## Fixture checks

The four conditions independently reverse observation-object order and JSON-schema enum order. Every condition retains the same 56 legal action IDs, action wording, and all non-order context. Enum order is reversed inside each actual schema group; group ordering remains unchanged. The offline preparation produced all four cells and no model outcomes.

The existing prior one-factor logs contain 80 decisions per run and use the same snapshot; they do not isolate both order factors. Their recorded latency medians are about 334–336 ms, but they are not evidence for the requested 2×2 effects.

## Request-seed correction

The initial 2×2 driver recorded a seed in its diagnostic structure but did not pass it into Ollama's actual `/api/chat` `options`. The candidate now passes the paired seed to `Ollama.complete`, and the Ollama client forwards it only when an integer seed is configured. A mocked transport test inspects the actual chat payload and verifies this field. This is a qualification-harness correction, not an application action-selection change.

## Verification

- `python -m unittest tests.test_inference tests.test_sable_reading_order -v`: **9 passed**.
- `python -m unittest discover -s tests -v`: **374 passed, 8 skipped**.
- Offline 2×2 preparation: **4 cells, 56 legal actions each, no inference**.
- Offline public-summary SHA-256: `fbc06075480b956ab6df69ac654e503012f4f363ccf77be137ceeb9693b57d6a`.
- Model/GPU trials: **not run**.

## Resource check

At 2026-12-23 20:01:51 PST, passive telemetry reported RTX 4090 utilization **22%** and **4,237 MiB / 24,564 MiB** in use. `ollama ps` showed no resident model. Windows GPU process enumeration included multiple processes whose identities were reported as insufficient permissions, so actual resource ownership could not be cleared. A YGGDRASIL world service and standalone Test Lab backend were also present; neither was touched. Calendar availability had previously shown no busy events in the requested date range, but calendar availability does not establish GPU availability or reserve a current-hour block.

No inference was started because the GPU was not cleared and no current-hour resource reservation/acknowledgment was received. The private RIGR coordination request also notes the missing second source state and asks whether a one-state exploratory block is acceptable. Until both the state scope and resource window are resolved, there are no `read_unread`, `next_page`, total-reading, other-action, or invalid-response outcome counts for the new 2×2.

## Recommendation

**No application change.** The fixture proves the factors can be independently manipulated without changing legal choices or wording, but no 2×2 model outcomes have been qualified. Keep the current resident action presentation unchanged. Resume only after a current GPU-hour reservation is confirmed, resource identities are clear, and either another source state is supplied or the scope is explicitly limited to event-3842 as exploratory evidence.
