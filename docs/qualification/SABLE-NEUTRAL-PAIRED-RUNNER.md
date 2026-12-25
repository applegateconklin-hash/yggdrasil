# Sable neutral-order paired runner readiness

## Disposition

**Offline runner component: PASS. Live model execution: NOT RUN.** The owner-cleared Test Lab worker remains the only acceptable host for eventual inference. This work does not create GPU authorization, launch a local model, alter Sable/Vesper, or install the candidate.

## Sealed input contract

The runner accepts the exact `prepare_matched` directory containing `public-summary.json` and `private-matched-requests.jsonl`. It verifies the private request SHA-256 against the public summary and each canonical request SHA-256, requires the six prepared states and all 48 pairs (96 requests), checks the qwen3.8:27b / 4096 context / 640 output / 0.65 temperature / thinking-off profile and paired integer model seeds, and confirms that the legal action set, action wording, system prompt, schema/decoder enum, options, and non-choice context match within each pair. It records the number of pairs whose candidate order actually differs; a randomized candidate may occasionally yield the same order as its baseline pair.

Execution order rotates the six state fixtures across eight seed blocks. Each pair is adjacent and existing-first versus neutral-first is balanced. Each sealed request is sent once, with no retry. The runner checks its injected guard before and after every request, enforces a 120-second restoration margin, checks the instrumented provider's actual `/api/chat` payload against the sealed request, writes a private request/response trace, and retains partial trace and a BLOCKED summary after refusals or errors.

The result groups valid action selections by exact action prefix and broad categories: `read_unread`, `next_page`, other reading, crafting, movement, inspection, reflection, waiting, and other. Invalid model responses are counted separately. The paired analyzer reports neutral-minus-existing risk differences in percentage points by category and state. For the overall estimate it first averages within each reused model-seed cluster across states, then bootstraps the eight seed clusters (5,000 deterministic percentile resamples). State-specific estimates use the eight paired seeds within that state. Incomplete or failed pairs are omitted from effect estimates and represented in the status/error counts. Synthetic test estimates validate arithmetic only and are not behavioral evidence.

## Authorization and integration boundary

`tools/sable_neutral_bundle_runner.py` has no CLI and cannot issue a clearance receipt or launch a model. `execute_bundle` requires a caller-owned guard and instrumented provider. `LabOllama` now captures its last actual chat payload and has an explicit opt-in for seeded sealed requests; ordinary Test Lab workers leave seeded requests disabled.

The existing Test Lab UI/backend does not yet expose a sealed Sable bundle run mode or call this executor. Do not manually invoke it with a fabricated guard, bypass owner-authenticated Start, or synthesize a receipt. The remaining engineering integration is a narrow owner-Start path that binds a validated bundle digest into the run configuration/receipt and calls the runner inside the existing Test Lab worker after its verified receipt, resource lease, stable GPU baseline, isolated Ollama, model digest, deadline guard, and GPU monitor are active. Until that adapter exists and a fresh window is authorized, this is not a live-run-ready UI feature.

## Offline verification

Focused CPU tests use only a synthetic provider and fake guard. They verify 96 calls across both conditions, preserved exact payload and seed, hash mismatch refusal, wire mismatch refusal, restoration-margin refusal, and seed-clustered effect arithmetic. Synthetic choices are test plumbing only, not autonomous resident behavior evidence. No Ollama request, GPU sample, worker process, receipt, or shared GPU lease was created.

## Next safe step

Complete the authenticated Test Lab worker adapter and add no-socket tests proving missing, mismatched, expired, or reused owner receipts refuse before inference. Then run the full CPU suite. Live execution still requires the separately documented host recovery/identity clearance and a fresh RIGR-authorized GPU window; do not infer clearance from low utilization alone.
