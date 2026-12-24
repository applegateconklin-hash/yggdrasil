# Sable reading-choice investigation: disposable model qualification

## Scope and preservation

This investigation used the installed `046.07a-history.2-hotfix.1` source in a separate development worktree. Its input is a standalone SQLite backup captured at event head 3842. The fixture opens a fresh disposable SQLite copy for every observation preparation. The source snapshot's SHA-256 remained `bd119a71808db702d24f0355bb38597e10a151e64f93067e204d0c12b241f90c` before and after the corrected offline run. Neither the installed release nor the live world was modified by this work.

## Historical evidence boundary

Events 3824–3841 identify recent `read_unread` selections and their decision IDs, timestamps, model, and provider token/duration metrics. The exact historical model-visible messages, complete offer order, responses, retry transcript, and memory exposures were not found in the inspected event rows. No MIMIR diagnostics database was present beside the selected world. The fixture below generates *new* requests from a later saved state; it does not reconstruct historical prompts.

## Disposable fixture and diagnostics

`tools.qualify_sable_reading_choices` prepares an ordinary decision observation from the standalone snapshot without inference. It checks the serialized and offered action sets, then changes one factor at a time. Every condition has the same 56 legal action IDs:

| Condition | Declared change |
| --- | --- |
| normal | None |
| reverse_order | Reverses offer order, including constrained-decoder enum order |
| balanced_wording | Replaces every offer description with a short action-kind availability sentence |
| without_current_reading | Sets only `current_reading_or_document` to null |
| without_recent_events | Clears only `recent_events` |

The saved state had no nonempty recalled-memory or cognitive journal section in the prepared observation. Removing those sections would be a no-op, so the fixture omits those conditions. This limits inference about memory and journal effects from this snapshot.

For a model run, each trial receives a new decision ID. A private, bounded JSONL record links that ID to the condition, exact system and user messages, constrained output schema, ordered offers, memory content visible in the request, the actual `/api/chat` payload at the local transport boundary, decoded response, provider metrics, validity, latency, and each retry. The tool does not request or store hidden reasoning. It rejects records over 128 KiB and confines output to `data/qualification`. Its public summary has condition names, request hashes, legal-action counts, and outcome counts only; it contains no prompt or response text. A fake-transport dry run verified the decision-ID linkage and private/public separation.

The offline run produced five distinct request hashes and verified 56/56 legal IDs in each condition. The source snapshot hash was unchanged. The private records contain the exact newly generated requests; they do not contain historical prompts.

## GPU and remaining dependency

Five `nvidia-smi pmon` samples showed Chrome and Edge WebView graphics/encode activity, with no Ollama runner in the process list. `ollama ps` listed no loaded model. A live Yggdrasil backend process was present; it was not stopped or changed. Graphics utilization alone did not establish a compute conflict. The owner authorized a new up-to-two-hour window. The standing shared-GPU procedure narrowed execution to one current-hour block. Brokkr Engineering Operations and the primary calendar were clear; the private, transparent reservation was 01:50–01:59 UTC on December 24, 2026, with a 02:00 hard cutoff. The completed event was shortened to 01:50–01:55 UTC. A process check found no competing model runner. The trials used the existing local Ollama service on port 11434; the model was absent before the run, 100% GPU resident during it, and explicitly unloaded at 01:54:40 UTC. `ollama ps` was empty and GPU memory returned from about 22,314 MiB to 4,817 MiB. The live Yggdrasil backend was left untouched.

## Repeated model decisions

Three 16-decision passes per condition produced 240 decisions. The middle pass reversed condition-block order to check a simple time/order confound. All 240 responses selected a legal action, with no retries, provider errors, or 640-token caps. Every actual `/api/chat` payload was captured privately and linked by a unique decision ID. Median inference latency over attempts was 334 ms, p95 was 2,773 ms, and maximum was 9,823 ms. The actual prompt token counts were constant within each condition: normal 2,399; reverse order 2,400; balanced wording 1,971; without current document 2,297; without recent events 2,360.

| Condition | `read_unread` | `next_page` | All reading | Other choices |
| --- | ---: | ---: | ---: | --- |
| normal | 26/48 | 0/48 | 26/48 | reflect 9, idle 12, rest 1 |
| reverse order | 45/48 | 1/48 | 46/48 | reflect 1, idle 1 |
| balanced wording | 6/48 | 15/48 | 21/48 | reflect 14, idle 2, rest 11 |
| without current document | 17/48 | 0/48 | 17/48 | reflect 13, idle 16, rest 2 |
| without recent events | 26/48 | 0/48 | 26/48 | reflect 16, idle 3, rest 3 |

The reverse-order `read_unread` counts were 16/16, 15/16, and 14/16 across the passes; normal counts were 7/16, 10/16, and 9/16. A two-sided exploratory Fisher test for all reading, reverse versus normal, gives p≈2.5×10⁻⁶. This supports a substantial presentation-order effect in this static saved-state decision. The reverse condition changed both the order of offer descriptions in the observation and order within the constrained decoder schema. It does not isolate which ordering surface caused the change.

Balanced wording changed all 56 action descriptions and shortened the request. It shifted choices from `read_unread` to `next_page`; all-reading counts (21/48 versus 26/48) do not support a stable change in reading overall (exploratory Fisher p≈0.41). Removing `current_reading_or_document` reduced reading to 17/48, but the difference from normal is uncertain at this sample size (p≈0.10); the `last_activity` reading cue remained present. Removing `recent_events` left reading at 26/48. This snapshot exposed no nonempty recalled-memory or cognitive journal section, so their individual effects remain untested. These static samples do not predict how Sable would act over multiple evolving turns, and model exposure alone does not prove causation.

The private JSONL files are in ignored `data/qualification/sable-reading-choices/live-20261224-0150*` directories. Their SHA-256 digests, in run order, are `A0508D09A9CBD5005EBDEEFA573D1E8CEB54FE56E4AAE90A1DE081F7F2EDDDC2`, `4A28329539074A1722E408FC2C2A17A25FE99A59574796C1A9385DE9D04D1BFF`, and `AAF89FD32C53E757DA2D20C4BA8A22F0D70C8EAD7CB9F6B6EAFFA9896981A474`. Public summaries contain hashes and counts only. No private journal, prompt, or response text is published.

## Recommendation

No production action-presentation change is warranted from this single saved state. The large order effect merits a separate, position-balanced study that distinguishes observation order from schema enum order and includes multiple saved states. Any later change should preserve every legal action and Sable's freedom to read. The installed release and live world remain unchanged.
