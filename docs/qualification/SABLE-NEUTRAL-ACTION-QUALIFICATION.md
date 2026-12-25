# Sable neutral action presentation qualification

## Disposition

**Offline engineering: PASS. Behavioral comparison: BLOCKED pending a cleared and authorized GPU window. No recommendation to adopt or enable the candidate yet.**

This work preserves the Sable 2×2 model results in [SABLE-READING-ORDER-2X2-STATUS.md](SABLE-READING-ORDER-2X2-STATUS.md). It does not modify Sable or Vesper, installed releases, or production settings.

## Source and preservation

- Branch: `codex/sable-neutral-action-qualification`
- Starting parent: `be9af02b98a58ca49b6ead04f57b0aa5620d91e0`
- Source Sable snapshot: event-3842 SQLite, SHA-256 `bd119a71808db702d24f0355bb38597e10a151e64f93067e204d0c12b241f90c`
- The source database is opened read-only and copied before every derived fixture. Its hash was unchanged after preparation and tests.
- No live model request, GPU inference, service launch, installation, or world activation occurred.

## Fixture coverage and offline preparation

Six disposable states were prepared: a newly awakened resident with zero reading progress, the saved resident currently reading, a workshop location, a resident-authored unfinished intention, a resident with a visible companion, and a high-action-count state. The five saved-state variants use isolated temporary SQLite copies; they are related to the single verified event-3842 source history. The fresh state is made in a new database, inherits only model/cognition configuration and world-definition settings, and awakens through the normal validated `awaken` action. It has no reading progress or local passage history.

| State | Legal actions | Notes |
| --- | ---: | --- |
| Fresh, no reading history | 33 | Fresh database, ordinary awakening, no read/page actions |
| Currently reading | 56 | Source snapshot state |
| Workshop | 32 | Foundry action offers include craft and workbench inspection |
| Unfinished project | 54 | Project created through the validated `intent_start` action |
| Companion | 19 | Garden state shows companion interactions |
| Numerous actions | 56 | Home state; same broad offer set as the reading source |

Eight paired model seeds were prepared per state, with an existing-order request and a neutral-order request per seed: **48 pairs / 96 request records**. Both conditions use Qwen `qwen3.8:27b`, context 4096, output 640, temperature 0.65, and thinking off. The model seed is identical within each pair. The candidate uses its own recorded presentation seed. Every request records full observation text, action-map order, schema enum order, settings, and request hash. The preparation explicitly did not execute inference.

Across each pair, action IDs, descriptions, availability, legality, and all non-choice observation fields are identical. All six pairs of conditions change the choice-map order; all 48 candidate requests keep every source action available. The exact decoder schema is retained, with enum order following the displayed action order. Each finalized observation stays within the existing `encode_observation` byte budget. The candidate is opt-in; the default path preserves normal ordering.

## Presentation-order finding and correction

An initial parity check on the unfinished-project state found that shuffling the offer map before opportunity projection could change which derived opportunity cards survived observation byte-budget truncation. Legal action IDs remained present, but a route card visible in one ordering could be absent in another. This is an unintended visibility effect caused by the sequence of `choices` iteration and the existing context trim, not by action wording or action validation.

The isolated candidate now derives opportunity cards from the original stable offer order while serializing the legal action map in neutral order. This leaves action order as the only observation-content difference and prevents the candidate from changing which opportunity evidence is retained. Regression checks compare all non-choice context exactly across all six states, including the project state that exposed the issue. No available action is removed, and no activity is favored.

## CPU verification

- Focused Sable and frame-bound regressions: **26 passed**.
- Full CPU suite: **392 passed, 8 skipped, 0 failed**, 220.978 seconds.
- Skip reasons remain platform/runtime availability (Windows symlink permission and pinned WASI assets).
- Tests cover fresh awakening, the six scenario states, identical action semantics, candidate-only order changes, stable opportunity visibility, deterministic ordering, opt-in default behavior, bounded context, schema enum preservation, and passing the paired seed to the actual Ollama request options.
- These checks prove fixture and request construction. They are not autonomous behavior evidence and cannot establish that the new candidate returns valid responses on the real model.

## GPU gate and behavioral results

A fresh read-only check at 11:09:03 PST on December 25, 2026 reported RTX 4090 utilization **19%**, memory **5,459 / 24,564 MiB**, P8, 37°C, and about 17.9 W instantaneous draw. `ollama ps` showed no resident model. `nvidia-smi` still listed active desktop/application compute processes and three PIDs without sufficient permissions to identify, including active OrcaSlicer processes in the ordinary process inventory. The preceding 10:55 sample was 29% and 5,403 MiB. One later lower sample does not establish a stable recovered baseline or clear those owners; the prior PCIe-loss cause is still unresolved. No inference was launched.

### Fresh guarded recheck — December 25, 2026

At 11:17:47 PST, the qualification's `stable_gpu_baseline()` guard collected two samples and refused before creating a worker or sending inference: utilization was 22% on the first sample, then 30% on the second, above the existing 25% limit. At refusal, 19,176 MiB of 24,564 MiB VRAM was free (above the 18,432 MiB minimum), temperature was 37°C, and power was approximately 18 W. The guard had observed no primary Ollama model on its first sample; the refusal occurred before the second sample's Ollama check. The process inventory contained 38 compute-associated PIDs, including desktop applications and OrcaSlicer; `GCC.exe` and `GBT_DL_LIB.exe` had no resolved executable path. This is not a stable quiet baseline, so recovery and resource clearance remain unverified. No inference, worker, lease, or receipt was created, and no process was changed.

Consequently, this assignment has no current-candidate action counts, reading/crafting/movement/inspection/reflection/waiting selections, invalid-response rate, effect size, uncertainty interval, or between-state behavioral variance. The previous Sable 2×2 evidence remains the only model-based effect isolation: it found an observation-order effect in a small one-history reading fixture and no observed decoder-enum effect. It cannot qualify this broader candidate.

## Evidence hashes

Private request records and regression log are outside Git because they include resident observations. The sanitized summary and this report are in Git.

| Artifact | SHA-256 |
| --- | --- |
| Private paired request JSONL (96 records, 1,436,208 bytes) | `910ea40b9aafedb5de51ae7d5a5a7fb15c870d6d89d9b59757ecf5da7999a8e3` |
| Sanitized public summary JSON (14,187 bytes) | `a2daafef8771f9bb97ff5cf8d2d680c33bed521a904daf4a2b4a25ade2ff75c5` |
| Full CPU regression log (67,856 bytes) | `10d4837f293b591f9c408244eed8c40c95971efa205ddc76244c7cb545f70cf4` |
| Source snapshot | `bd119a71808db702d24f0355bb38597e10a151e64f93067e204d0c12b241f90c` |

## Recommendation and next gate

Keep the candidate isolated and disabled. The original Sable 2×2 shows that presentation order can influence choice in a constrained state, so a broader comparison is justified. The offline correction removes a discovered ordering-to-card-visibility coupling, but only actual matched model trials can show whether neutral ordering reduces unintended bias across states. Before that trial, obtain a fresh GPU recovery check and authorized exclusive window; then execute paired existing-order versus neutral-order requests with exact captured payloads, and report action-category counts, invalid responses, paired state/seed effects, and uncertainty. Do not tune toward a desired activity distribution or install the candidate as part of this assignment.
