# Resident computing reliability qualification — 046-06C

Source parent: `7ec4f83c1c2c909b7556e92cc0a6fa3f552af432`. Branch: `codex/ygg-046-06c-reliability`.

## CPU fairness

`python tools/resident_compute/benchmark_cpu_fairness.py` starts three disposable CPython-WASI environments under one three-slot admission ledger. One waits for input. The other two wait behind a start barrier, then execute CPU-bound loops with a finite 20 billion fuel allowance, eight seconds of active wall time and twenty seconds of total session time. The interactive program first receives a no-contention input. Its second input is sent only after both CPU programs have started computing and remain in `running` state.

Five independent passing runs are in [cpu-fairness-repeated.json](../../evidence/046-06c/cpu-fairness-repeated.json). The no-contention input-to-output samples were 3.863–70.060 ms; four of five were below 4.3 ms. The competing input-to-output samples were 3.832–4.142 ms. Both CPU programs were in `running` state at every competing input. Their cancelled process CPU times ranged from 0.3594–0.4844 s per run, and every host admission ledger returned to zero reservations. No starvation or interactive slowdown was observed in these five short runs. They do not bound rare stalls, long-duration fairness or saturated-host behavior. The 70.060 ms no-contention outlier warrants further measurement before any scheduler conclusion.

## Open work

- Demonstrate real volume-full behavior on a bounded disposable volume without filling the primary host volume, then qualify snapshot publication and restart recovery.
- Measure longer-duration CPU-bound fairness and investigate the 70.060 ms no-contention outlier. A fair scheduler change is not justified by the current short-run evidence.
- Complete deterministic tokenizer-backed budgeting for arbitrary supported requests. The initial measurement at commit `f66b411` found a 4,206-token continuity request against 4,096 context. The current branch removes duplicated project facts, trims optional world history earlier for computer observations, and retains the authored purpose, revision, edited file, saves, and legal actions. A new [model-request.json](../../evidence/046-06c/model-request.json) sample measures 3,859 tokens including the 640-token response allowance, leaving 237 tokens before the configured context limit. The qualifier now fails if this fixture loses required continuity or exceeds its wire-JSON budget. Ollama's chat template and other world states are still unmeasured; the current fixed byte reserve is a bounded correction for this fixture, not a general tokenizer-backed guarantee.
- Assemble release-bound independent containment review materials. Independent approval is a separate gate.

Production execution remains disabled. All current 06C fixtures are synthetic and use no model inference or GPU.
