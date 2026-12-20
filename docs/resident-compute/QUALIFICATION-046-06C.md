# Resident computing reliability qualification — 046-06C

Source parent: `7ec4f83c1c2c909b7556e92cc0a6fa3f552af432`. Branch: `codex/ygg-046-06c-reliability`.

## CPU fairness, initial sample

`python tools/resident_compute/benchmark_cpu_fairness.py` starts three disposable CPython-WASI environments under one three-slot admission ledger. One waits for input. The other two execute CPU-bound loops with a finite 20 billion fuel allowance, eight seconds of active wall time and twenty seconds of total session time. Input is sent only after both CPU programs print a startup marker and remain in `running` state.

The first passing run is in [cpu-fairness.json](../../evidence/046-06c/cpu-fairness.json): the interactive turn completed in 0.078 s while both CPU programs were running. The two cancelled CPU programs accrued 0.4688 s and 0.3750 s of processor time. The host admission ledger returned to zero active reservations. This run demonstrates responsiveness under concurrent CPU demand but does not establish a scheduler fairness distribution or a rare starvation bound. Repeated samples and a no-contention control are still needed before deciding whether a separate fair scheduler is necessary.

## Open work

- Demonstrate real volume-full behavior on a bounded disposable volume without filling the primary host volume, then qualify snapshot publication and restart recovery.
- Measure repeated CPU-bound fairness and a no-contention interactive baseline.
- Implement deterministic model context budgeting with required-field preservation. The first complete serialized-request measurement is in [model-request.json](../../evidence/046-06c/model-request.json). The synthetic initial request used 3,030 tokenizer tokens, or 3,670 with the configured 640-token response allowance. The project-continuity request used 3,566 tokens, or **4,206** with the response allowance, exceeding the configured 4,096 context by 110. These are wire-JSON counts; Ollama's model chat template is not yet measured. The current byte-budget heuristic is insufficient for this case.
- Assemble release-bound independent containment review materials. Independent approval is a separate gate.

Production execution remains disabled. All current 06C fixtures are synthetic and use no model inference or GPU.
