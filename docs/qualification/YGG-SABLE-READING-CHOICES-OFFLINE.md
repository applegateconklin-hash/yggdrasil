# Sable reading-choice investigation: offline checkpoint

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

The offline run produced five distinct request hashes and verified 56/56 legal IDs in each condition. The source snapshot hash was unchanged. No live model trial has run, and no action-distribution finding is claimed.

## GPU and remaining dependency

Five `nvidia-smi pmon` samples showed Chrome and Edge WebView graphics/encode activity, with no Ollama runner in the process list. `ollama ps` listed no loaded model. A live Yggdrasil backend process was present; it was not stopped or changed. Graphics utilization alone does not establish a compute conflict. Exclusive resource coordination and an authorized absolute cutoff remain necessary before inference. The prior YGG-048 GPU windows do not authorize this new trial. No model trial was started.

After a window is approved, run repeated matched decisions from this fixture, inspect private request/response records and the public action counts, and report invalids, retries, latency, and condition differences. Treat memory exposure as availability, not proof of causal influence. No action-presentation change is warranted from this offline checkpoint alone.
