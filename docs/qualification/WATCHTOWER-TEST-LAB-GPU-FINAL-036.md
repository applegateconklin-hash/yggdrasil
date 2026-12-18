# WATCHTOWER Test Lab GPU path correction 036

Source parent: `5e88c0d6139d58b7bdb7c5feb5c954205832b58a`. Coordinator dispatch: `c877bf454e21ddc4a300e7bcd1b5918b548b5cd5`, `docs/operations/dispatch/YGG-20261217-TEST-LAB-GPU-FINAL-036.md`. Candidate branch: `codex/watchtower-test-lab-gpu-final-036`.

## Correction

The owned Ollama service must report exactly one model after preflight, at each arm start and end, and at final completion. The model name, digest and context length must match the saved profile; positive model size must be fully resident in VRAM. The worker records each result in `residency.jsonl`. The actual GPU request is checked for model, context, output, temperature and thinking settings; an unexpected seed is refused. The worker claims the consumed clearance before resource probing, so a failed probe cannot be retried with the same receipt.

NVIDIA process checks now bind baseline PIDs and names to their OS creation times. Missing or recycled identities are refused. A malformed primary Ollama `/api/ps` response is refused. The existing 18 GiB start floor remains; a running owned experiment stops if free VRAM falls below 600 MiB. Arm and final deadline checks and a timestamped release receipt retain the 120-second inference cutoff margin. Late or unverified release marks the run BLOCKED. Partial evidence is retained.

## Verification

- Focused clearance and no-socket GPU worker checks: **16/16 passed**. Tests cover full and partial residency, model/profile drift, actual wire settings, missing/recycled OS identities, runtime VRAM pressure, malformed primary residency, single-use claim after a failed first probe, release timing and the complete clearance/preflight/two-arm/release path with a fake Ollama transport and service. The latter completes 2/2 qualified mock decisions per arm and records six residency stages. This is functional evidence only.
- Full regression: **225/225 passed in 107.111 seconds**. Python `compileall` for `yggdrasil`, `tools` and `tests`; `node --check` for both web entry points; and `git diff --check` passed.
- Prior actual disposable browser comparison and 2,000-decision mock scaling evidence are retained in the [035 report](WATCHTOWER-TEST-LAB-OVERNIGHT-035.md); they were not repeated because action counting and GUI code did not change.

## Retained negative results and limits

An initial focused run failed two older synthetic WDDM fixtures without process creation times. After correction, a new no-socket test exposed two Windows SQLite handle cleanup failures and then an uncommitted synthetic clearance row. The test and worker now close their read connections, the fixture commits its row, and the focused rerun passes. None of those runs used real GPU inference or a resident world.

No real model/GPU Test Lab run, production installation, or physical phone acceptance occurred in 036. The installed desktop shortcut still targets the earlier production release; this candidate must be launched against a disposable world for initial owner experiments. Calendar/project clearance remains owner attested and an already-open WDDM graphics process becoming busy under the same OS identity is not provably idle by this guard. No production world or resident record was modified.
