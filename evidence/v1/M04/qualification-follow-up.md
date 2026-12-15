# MIMIR independent qualification follow-up

**Disposition BLOCKED.** The scheduled CPU-only run has no results yet. Real, production-matched
GPU qualification still needs an authorized window. The production simulation stayed online.

## Verified on December 15, 2026

- Windows `python -m unittest discover -s tests -v` passed all 99 tests on qualification source
  `7d10dd5aa683a729ce1b3df992276e7c16509df8`. The independent candidate runtime is
  `e959e2ce3859aebec55e44019c569cad1bb7e1b4`; the harness changes do not alter it.
- The fixture-only rehearsal sealed three matched starting states for both arms against baseline
  `d6df2b787a1022e51ffbafed7a99d82adbbe5ae4`. The [fixture prompt audit](qualification-paired-prompt-audit.json)
  records context composition and offered actions. It made zero model calls and produced no new
  behavioral observations.
- The earlier held-restart check on a disposable, migrated snapshot reopened the same lineage twice
  and verified preserved history with autonomy held. Its private proof SHA-256 is
  `2b27ffc74c75f18fecc2be4dc6795de33ee14926832f391ede6d5d6cc087c4b9`.
- A refreshed [GPU profile summary](qualification-gpu-profile-summary.json) records production
  Qwen model and settings plus actual VRAM residency. The private sealed profile includes the local
  Ollama version and model digest for matching the GPU run. Collection only read production metadata.

| Evidence | SHA-256 |
| --- | --- |
| [Windows unittest log](qualification-unittest.log) | `0a1fc469be2b9f5f667b20550e66be061e4a7570ac1f1b86d5cf8d7c25169436` |
| [Fixture prompt audit](qualification-paired-prompt-audit.json) | `1cc1a80d9b930c40c58cc86d68b8523d7fa274cb2396b3dec81ceca7a2124d71` |
| [GPU profile summary](qualification-gpu-profile-summary.json) | `e58a1bbf73879c526db48ce80afc61211536553d7b3a8f4b06739228cdaa1b9a` |

## Scheduled and authorized work

The 10:05 p.m. Pacific December 15 CPU-only automation remains pinned to the tested qualification
checkout. It saves matched starting snapshots, prompt and action traces, timing, actual completed
actions and final state to private local evidence. Raw records stay private. A CPU result is
preliminary behavioral evidence.

The [GPU procedure](../../../docs/design/MIMIR-GPU-QUALIFICATION.md) specifies three counterbalanced
pairs at 45 minutes per arm, totaling 270 measured minutes. Reserve at least 285 minutes to allow
for setup and cleanup. Confirm the sealed profile and production residency before starting. Qualify
on disposable fixtures with the installed production model. Compare accepted actions, repeated
sequences, grounded interactions, passages actually read and voluntary intention progress. Run only
during an owner-authorized window.

## Integrated candidate gate

A dry Git merge check with WATCHTOWER `eb280bfa2ea7e8e809795716b841cf71997c7381` found no conflicts.
Build a combined candidate after both independent qualifications. On a disposable copy, rerun both
full suites and the Windows HTTPS phone harness. Check lifecycle grants, lost responses, replay and
concurrency with scheduled cognition active. Verify same-world stop and restart preserve reading
and intentions, fresh awakening preserves the original lineage, and action and diagnostics export
work on desktop and WATCHTOWER. Compare preserved application rows through the combined migration
and reopen the copied world twice. Keep both independent branches and their evidence unchanged.
