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

Across each pair, action IDs, descriptions, availability, legality, and all non-choice observation fields are identical. All 48 pairs change only the observation choice-map order, and every candidate request keeps every source action available. The decoder schema and enum order remain identical to the ordinary offered-action order in both conditions. Each finalized observation stays within the existing `encode_observation` byte budget. The candidate is opt-in; the default path preserves normal ordering.

## Presentation-order finding and correction

An initial parity check on the unfinished-project state found that shuffling the offer map before opportunity projection could change which derived opportunity cards survived observation byte-budget truncation. Legal action IDs remained present, but a route card visible in one ordering could be absent in another. This is an unintended visibility effect caused by the sequence of `choices` iteration and the existing context trim, not by action wording or action validation.

The isolated candidate now derives opportunity cards from the original stable offer order while serializing the legal action map in neutral order. Runtime schema construction uses the original offered-action map, so the candidate does not couple displayed choice order to decoder enum order. Default schema group order is restored to its pre-candidate first-seen order. Tick identity is canonicalized numerically, so `42` and `42.0` produce the same seeded order. This prevents changes to opportunity evidence, default decoder presentation, or random order based only on a numeric type representation. Regression checks compare all non-choice context exactly across all six states, including the project state that exposed the earlier issue. No available action is removed, and no activity is favored.

## CPU verification

- Corrected Sable suite before paired-runner work: **20 passed**. The current focused suite, including the paired runner, is **25 passed**.
- Final full CPU regression including the paired runner, paired effect analysis, exact schema reconstruction, path checks, and transport opt-in checks: **400 tests, 8 skipped, 0 failures**, 224.921 seconds. The first captured run hit a timing race in unrelated `test_trace_delay_recovers_pre_cutoff_commit_once` (absolute deadline expired before its expected trace-emission delay error); that test passed alone. Subsequent complete reruns passed, including this final source state. All logs are retained privately.
- One preceding full-suite attempt reported a transient Windows `PermissionError` in the unrelated Test Lab reservation worker test: the status file was temporarily unreadable and cleanup found `actions.jsonl` still held open. The isolated test passed, and the subsequent full-suite rerun passed. Both logs are retained outside Git.
- Skip reasons remain platform/runtime availability (Windows symlink permission and pinned WASI assets).
- Tests cover fresh awakening, the six scenario states, identical action semantics, candidate-only observation order changes, stable opportunity visibility, deterministic ordering, numeric tick canonicalization, unchanged default schema group order, bounded context, fixed decoder enum order, and passing the paired seed to the actual Ollama request options.
- These checks prove fixture and request construction. They are not autonomous behavior evidence and cannot establish that the new candidate returns valid responses on the real model.
- Corrected offline preparation was independently read back: 96 records / 48 pairs; all 48 changed observation ordering while holding output schema, decoder enum, action wording, legal set, settings, and non-choice context constant. Every record is marked `trial_executed=false`.

### Sealed paired-runner preparation

RIGR identified that the earlier candidate-only `run` entry point could not execute the full prepared comparison. A new hash-verifying paired runner component now validates and schedules all 96 requests across 48 matched pairs. It keeps paired conditions adjacent, rotates scenario order across seed blocks, passes the recorded integer seed, validates actual chat payloads, checks the caller-owned worker guard around each request, and stops before the 120-second restoration margin. Focused tests exercised the complete runner path with a synthetic provider only; they are not model behavior evidence. The authenticated standalone Test Lab now imports, saves, and executes only the reviewed bundle through its ordinary local-owner Start and signed single-use receipt path. The Test Lab import/save/Start checks and the worker recheck the exact reviewed public-summary hash (`eb81fabbdf693263ed29246d21db2de4f6a3d33cc3166e045d2bb5440507f54d`), private request hash (`f6a601771e452e2a20d95bb8f17d5e9c1893e689f49108548edf192b03cdfa09`), and source snapshot hash (`bd119a71808db702d24f0355bb38597e10a151e64f93067e204d0c12b241f90c`). The standalone API is version 4. Private requests and responses are downloadable only in the local Windows Administrator session. A real headless Chrome run connected to a temporary Test Lab with no world loaded, imported the exact bundle, saved the 2 × 48 configuration, read it back through the API, and shut down gracefully. It did not call readiness, create a worker, inspect GPU telemetry, or send inference. The integration seam and receipt binding are documented in [SABLE-NEUTRAL-PAIRED-RUNNER.md](SABLE-NEUTRAL-PAIRED-RUNNER.md).

## GPU gate and behavioral results

A fresh read-only check at 11:09:03 PST on December 25, 2026 reported RTX 4090 utilization **19%**, memory **5,459 / 24,564 MiB**, P8, 37°C, and about 17.9 W instantaneous draw. `ollama ps` showed no resident model. `nvidia-smi` still listed active desktop/application compute processes and three PIDs without sufficient permissions to identify, including active OrcaSlicer processes in the ordinary process inventory. The preceding 10:55 sample was 29% and 5,403 MiB. One later lower sample does not establish a stable recovered baseline or clear those owners; the prior PCIe-loss cause is still unresolved. No inference was launched.

### Fresh guarded recheck — December 25, 2026

At 11:17:47 PST, the qualification's `stable_gpu_baseline()` guard collected two samples and refused before creating a worker or sending inference: utilization was 22% on the first sample, then 30% on the second, above the existing 25% limit. At refusal, 19,176 MiB of 24,564 MiB VRAM was free (above the 18,432 MiB minimum), temperature was 37°C, and power was approximately 18 W. The guard had observed no primary Ollama model on its first sample; the refusal occurred before the second sample's Ollama check. The process inventory contained 38 compute-associated PIDs, including desktop applications and OrcaSlicer; `GCC.exe` and `GBT_DL_LIB.exe` had no resolved executable path. This is not a stable quiet baseline, so recovery and resource clearance remain unverified. No inference, worker, lease, or receipt was created, and no process was changed.

RIGR acknowledged the refusal and issued no GPU window. It directed that there be no further GPU probe, process termination, or reservation without clearance. The candidate remains disabled; the model comparison is unstarted.

Consequently, this assignment has no current-candidate action counts, reading/crafting/movement/inspection/reflection/waiting selections, invalid-response rate, effect size, uncertainty interval, or between-state behavioral variance. The previous Sable 2×2 evidence remains the only model-based effect isolation: it found an observation-order effect in a small one-history reading fixture and no observed decoder-enum effect. It cannot qualify this broader candidate.

## Evidence hashes

Private request records and regression log are outside Git because they include resident observations. The sanitized summary and this report are in Git.

| Artifact | SHA-256 |
| --- | --- |
| Private paired request JSONL (96 records, 1,436,208 bytes) | `910ea40b9aafedb5de51ae7d5a5a7fb15c870d6d89d9b59757ecf5da7999a8e3` |
| Sanitized public summary JSON (14,187 bytes) | `a2daafef8771f9bb97ff5cf8d2d680c33bed521a904daf4a2b4a25ade2ff75c5` |
| Full CPU regression log (67,856 bytes) | `10d4837f293b591f9c408244eed8c40c95971efa205ddc76244c7cb545f70cf4` |
| Source snapshot | `bd119a71808db702d24f0355bb38597e10a151e64f93067e204d0c12b241f90c` |

The corrected offline-preparation artifacts are a separate immutable revision:

| Artifact | SHA-256 |
| --- | --- |
| Corrected private paired request JSONL (96 records) | `f6a601771e452e2a20d95bb8f17d5e9c1893e689f49108548edf192b03cdfa09` |
| Corrected sanitized public summary JSON | `eb81fabbdf693263ed29246d21db2de4f6a3d33cc3166e045d2bb5440507f54d` |
| First full-suite log (394 tests; one transient Test Lab test error) | `a676de044aa8f7abcc75e85cbfe3898461718b3c1242c3026fdbf88be334eee4` |
| Final full-suite log (394 passed, 8 skipped) | `7e90ec7c98e6382e0d527369a610702b5b9202894a1fcc76a82038eb42f42e7a` |
| Paired-runner full-suite first attempt (399 tests; one deadline-ordering timing failure; 70,096 bytes) | `9A52669CC7D8AA6AF50FDCF7D867D815C8AE16E5FAE06FDC87B402F1DBFE5076` |
| Paired-runner full-suite repeat (399 tests, 8 skipped, no failures; 69,208 bytes) | `2F3CFF5CDE3CCBA9F8576E134F51702F42F2D3A02674CFA167E878279B753026` |
| Final paired-runner full-suite (399 tests, 8 skipped, no failures; 69,208 bytes) | `A06D22A451CE7679865056E243ACC4CEED1BEB3DF1AF9334F844565EA77BC279` |
| Paired-effect-analysis final full suite (400 tests, 8 skipped, no failures; 69,394 bytes) | `D3B76CDD698CCAB4E5723A7C0CB0093A74E9E2D8B2690860C796270A5C8A41E0` |
| Sealed Test Lab integration final full suite (405 tests, 8 skipped, no failures; 70,270 bytes) | `7AFA1DB13BBB4616E376EACF1C11396D01FE08B6658714631BF5ADC2290CDD18` |

## Recommendation and next gate

Keep the candidate isolated and disabled. The original Sable 2×2 supports an observation-order effect in a constrained one-history fixture, so broader comparison remains justified. RIGR's review identified that the former 24-request candidate check changed observation and decoder enum order together; those counts are confounded and cannot qualify neutral presentation. Corrected preparation now holds the production decoder schema fixed and changes only observation choice order. Actual matched model trials remain necessary to estimate action-category counts, invalid responses, paired state/seed effects, and uncertainty. Do not tune toward a desired activity distribution or install the candidate as part of this assignment.


### Authenticated Test Lab adapter and browser verification

The sealed comparison is available from the standalone Test Lab only after importing the reviewed two-file bundle from a local Windows Administrator session. Configuration validation pins Qwen `qwen3.8:27b`, context 4096, output 640, temperature 0.65, thinking off, two named conditions, 48 requests per condition, and the 120-second restoration margin. The imported stop cutoff is blank; entering a cutoff is not a GPU reservation or owner authorization. The usual readiness and Start path remains authoritative: owner Start creates the signed single-use receipt; the worker verifies it, its lease, exact model profile, GPU telemetry, model digest and resident VRAM before inference. The adapter adds no bypass or manual receipt path. The runner rechecks the approved bundle immediately before requests, records the exact chat wire trace and paired outcomes, retains partial evidence on cancel/failure, and labels selected model choices as observation outputs rather than executed world actions. No world fixture is created or mutated for this mode.

Real-browser qualification used installed Chrome headless against a disposable standalone server. The browser connected without loading the world UI, imported the approved bundle, confirmed the stop cutoff was initially blank, entered a test-only cutoff, saved and read back the exact 2 × 48 configuration at API v4, and the server shut down cleanly. It verified that sealed feature controls are absent, the captured inference profile is locked, and the stop cutoff remains editable. The isolated check did not click Check readiness or Start. Browser report SHA-256: `cea9abd231e922e59b8db5cc2a652c601f71e19df1ba0f9091f046a8957e2fc2`; screenshot SHA-256: `1ecfd9c10eb21a5cfdac109836923ccd6cfba63e2042eb7463e152e35aebdcbc`. Both full files remain outside Git in the local qualification evidence root. The tested browser harness is `tools/test_lab_sable_bundle_browser_qualify.py` and `tools/test_lab_sable_bundle_browser.mjs`.

Final integration verification on 2026-12-25: focused Sable/Test Lab tests passed (two symlink tests skipped because this Windows account cannot create symlinks); the complete regression suite passed 405 tests, skipped 8, failed 0 in 232.048 seconds. Node syntax checks, Python compilation, and `git diff --check` passed. A final Chrome headless run used output root `D:\YGGDRASIL\data\qualification\sable-neutral-lab-browser-v16\`: report SHA-256 `A9D596EA42239CE2F03EE00849161946A1ABB7924C7C5DEFC72564A110EFB73A`, screenshot SHA-256 `D48F2C8CD2A7131AD8D7AD71C45B859930A9ABA7FC784601641D4C5495E034CA`. The visible sealed Activity/overview labels now describe model choices and request time; no simulated world actions or simulated time are implied. Full private evidence remains outside Git. CPU regression log: `D:\YGGDRASIL\data\qualification\sable-neutral-final-cpu-v2.log`.
