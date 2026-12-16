# MIMIR production-matched GPU qualification — December 16, 2026

**Disposition: FAIL. Do not deploy the MIMIR candidate to Vesper.** The six
matched 45-minute arms and minimum sample-size gate completed on the installed
`qwen3.8:27b` model. The candidate reduced repeated reflections and journal
context saturation, but across all three fixtures it made no moves and no
distinct environmental interactions, while the baseline made 31 moves and 14
distinct interactions. Neither runtime completed a project-linked intention.
These are observations of model-selected actions, not activity quotas or a
judgment about Vesper's preferred lifestyle.

## Conditions and recovery

| Item | Verified result |
| --- | --- |
| Baseline | `d6df2b787a1022e51ffbafed7a99d82adbbe5ae4` |
| Corrected candidate plus harness-only Ollama discovery fix | `0b8c4b7e02bcb431bb89b8af0ae5b15f13ceb0e0` |
| Model and Ollama | `qwen3.8:27b`, Ollama `0.40.22`, fully GPU resident |
| Production inference settings | 4,096 context tokens; 640 output tokens; 11-second decision interval |
| Trial | Three matched fixtures, counterbalanced order, six 2,700-second arms; local matched Archive replies with no outbound traffic from trial worlds |
| Sample size and inference | 104–195 accepted actions per arm; 1,327–1,336 matched GPU samples per arm; candidate clean; no mock inference |
| Owner worlds | Vesper paused in place during measurement. His prior stopped state and the original fresh-world desktop selection and pause state were restored. Protected record counts did not decrease. |
| Disposable restart check | Same lineage; two held reopens; identity, relationships, memories, journals, creations, reading and original event prefix preserved; zero inference calls. |

The first launch stopped safely before an arm because installed Ollama emitted
`library=CUDA` while the harness expected lowercase `cuda`. The harness-only
repair also waits for delayed device discovery. Four targeted unit tests and
a real isolated Ollama startup check passed before the second launch. That
launch completed 65 baseline decisions but stopped on an invalid Windows GPU
performance-counter sample. The third launch retried a bounded number of
fresh counter samples, failed closed if they stayed unavailable, and completed
all six arms. Both earlier partial traces remain private; neither is included
in the paired results below. Each interruption restored both owner worlds.

## Actual completed actions

| Fixture | Runtime | Actions | Reflections | Longest reflection run | Moves | Distinct environment interactions | Distinct local passages | Repeated local passages | Near-duplicate journals | Project-linked completions |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Journals | Baseline | 195 | 139 | 12 | 0 | 1 | 5 | 39 | 10 | 0 |
| Journals | Candidate | 137 | 88 | 7 | 0 | 0 | 5 | 36 | 1 | 0 |
| Reading | Baseline | 173 | 70 | 11 | 16 | 5 | 4 | 7 | 3 | 0 |
| Reading | Candidate | 130 | 65 | 6 | 0 | 0 | 9 | 49 | 0 | 0 |
| Projects | Baseline | 179 | 62 | 9 | 15 | 8 | 7 | 10 | 3 | 0 |
| Projects | Candidate | 104 | 31 | 2 | 0 | 0 | 3 | 9 | 0 | 0 |

The candidate's context contained no prompts with three or more journal
excerpts; the baseline had 177, 97 and 98 in the respective fixtures. Journal
title reuse fell from 91 to 33 across all arms, and near-duplicate journals
fell from 16 to 1. Candidate reflection pacing rose from about 12–14 seconds
to about 22–26 seconds median between actions. The baseline had three
malformed outputs in the journal fixture; the candidate had no recorded
inference or validation failures across the six-arm comparison.

The reading candidate opened more distinct passages in its matched fixture
but repeated many more passages; it did not move. In the projects fixture,
the baseline moved, inspected objects, and revised projects, while the
candidate mainly idled, reflected, read and rested. Neither side read an
Internet Archive passage. These trials do not establish that the resident
would or should explore in every session. They do show that this candidate
has not demonstrated the required environmental grounding and voluntary
intention continuity under the matched conditions.

## Evidence integrity

Private raw trial evidence is under
`D:/YGGDRASIL/data/release-recovery/owner-windows-20261215/mimir-gpu-run-20261216-retry2/trial/`.
Its 207-file SHA-256 manifest was independently checked with zero mismatches.
The production-world recovery and restart check is under
`D:/YGGDRASIL/data/release-recovery/mimir-window-20261216/retry2/`.
No raw owner-world records, prompts, or model reasoning are published.

| Private evidence file | SHA-256 |
| --- | --- |
| `trial/comparison.json` | `fb969656956264e863fc47100ab4340977e8203726add57f41f9ae90434faf4f` |
| `trial/sha256.json` | `aa57bddc06113e6ef25503ee852dce95a3cb404aaa7feaa9969eb9492964641f` |
| `mimir-gpu-run-20261216-retry2/operator-receipt.json` | `fb6454542ed5e68dc670fcb182430ba940cce7ca6401d16b7c72749d08110a3f` |
| `retry2/vesper-preservation-check/restart-proof.json` | `2b27ffc74c75f18fecc2be4dc6795de33ee14926832f391ede6d5d6cc087c4b9` |
| `retry2/verified-status.json` | `6767c0581d15446df497ad641d3bda6a63a11fa813870656e1a32aa5ee5e712f` |

The original coordinator `status.json` incorrectly copied the *first*
attempt's `BLOCKED` receipt after its retry runner returned success. That raw
status was retained. The authoritative retry runner receipt reports
`MEASURED`, six arms and restored production backend; independent checks of
the comparison, SHA-256 manifest, desktop selection and both world snapshots
are sealed in `verified-status.json`. The behavioral disposition remains
**FAIL** regardless of the coordinator reporting error.

## Next engineering step

Investigate why the corrected context did not surface actionable places,
objects and project continuations in the three fixtures. Keep all actions
legal and model-selected; do not add movement quotas or forced diversity.
Qualify a revised candidate with matched inference and disposable worlds
before requesting separate production activation. Vesper's production MIMIR
configuration remains unchanged.
