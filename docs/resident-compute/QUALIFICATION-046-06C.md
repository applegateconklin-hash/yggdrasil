# Resident computing reliability qualification — 046-06C

Source parent: `7ec4f83c1c2c909b7556e92cc0a6fa3f552af432`. Branch: `codex/ygg-046-06c-reliability`.

## Bounded host-volume-full recovery

The owner approved one elevated step to mount a disposable 64 MiB VHDX; the helper detached it after the test. The six local fixture attempts exposed two test problems before the final passing run: a 1 MiB filler write left 913,408 bytes available for a small snapshot, and buffered writes raised a second `ENOSPC` during stream close. The final fixture used unbuffered filling to reach **zero free bytes** and attempted a quota-compliant 128 KiB replacement snapshot. No primary host volume was filled. See [real-volume-full.json](../../evidence/046-06c/real-volume-full.json).

The final attempt received actual host `OSError` with `errno=28`, then SQLite `SQLITE_FULL`. The adapter now maps that database failure to a structured `storage_unavailable` error. After release and restart, the previous source checksum matched, its saved revision was readable, and `PRAGMA integrity_check` returned `ok`. The interrupted execution recovered as `service_interruption`. A full volume cannot reliably persist a more specific terminal reason in the same database; the caller receives the truthful immediate error, while the durable recovery state remains conservative. The test uses a completed synthetic worker to exercise snapshot publication; it is not evidence of a guest program completing while the volume is full.

## CPU fairness

`python tools/resident_compute/benchmark_cpu_fairness.py` starts three disposable CPython-WASI environments under one three-slot admission ledger. One waits for input. The other two wait behind a start barrier, then execute CPU-bound loops with a finite 20 billion fuel allowance, eight seconds of active wall time and twenty seconds of total session time. The interactive program first receives a no-contention input. Its second input is sent only after both CPU programs have started computing and remain in `running` state.

Five independent passing runs are in [cpu-fairness-repeated.json](../../evidence/046-06c/cpu-fairness-repeated.json). The no-contention input-to-output samples were 3.863–70.060 ms; four of five were below 4.3 ms. The competing input-to-output samples were 3.832–4.142 ms. Both CPU programs were in `running` state at every competing input. Their cancelled process CPU times ranged from 0.3594–0.4844 s per run, and every host admission ledger returned to zero reservations. No starvation or interactive slowdown was observed in these five short runs. They do not bound rare stalls, long-duration fairness or saturated-host behavior. The 70.060 ms no-contention outlier warrants further measurement before any scheduler conclusion.

Four further independent runs used 1 MiB repeated SHA-256 work and a 0.5 second competition interval; see `cpu-fairness-sustained-1.json` through `-4.json`. All eight CPU states at input were `running`. Competing input-to-output latencies were 125.878, 3.844, 3.960 and 4.897 ms; baselines were 3.825–4.278 ms. Both guests received CPU time in every run, and admission returned to zero. The first latency is a real outlier, so these runs do not justify a claim of a hard interactive latency bound. A two-second competition attempt ended with both CPU guests at `execution_timeout` from the configured 20 billion fuel cap before input submission; raising the fuel above the supported limit was rejected. The cap limits how long a single CPU-bound guest can run and prevents using this workload for longer continuous scheduling analysis. No fair scheduler change is justified by these samples alone.

## Model request budget

`yggdrasil.model_context_budget.fit_request` now accepts a selected-model token counter, counts the complete serialized `/api/chat` payload, reserves the configured output and a separate provisional chat-template allowance, and trims optional observation fields in a deterministic order. It preserves legal action keys, pending messages and active project identity, purpose, revision, edited file and saved progress. If those facts cannot fit, it raises `ContextBudgetExceeded`. `Ollama` can inject this counter and refuses an oversized request before `/api/chat`; existing service constructors do not inject a tokenizer yet, so this is a qualification interface, not a production-enabled guarantee. Four focused tests pass, including provider refusal before chat.

The [model-request.json](../../evidence/046-06c/model-request.json) synthetic fixture was rerun with the verified `qwen3.8:27b` GGUF tokenizer. Its two full serialized requests counted 3,012 and 3,241 wire tokens. With 640 reserved output tokens and a provisional 128-token chat-template allowance, both fit 4,096 context without trimming; the continuity request has 87 tokens of remaining margin under that allowance. An oversized optional-history stress fixture was then pruned to 3,133 wire tokens while preserving the full project continuity and legal action keys. The exact Ollama-rendered chat template is still unmeasured. This evidence does not establish that an arbitrary supported world state fits, and does not authorize real-model inference or GPU use.

## Open work

- Repeat the real volume-full test on any final release artifact selected for integration. The current evidence is scoped to this 06C branch and a disposable mounted VHDX.
- Measure longer-duration CPU-bound fairness and investigate the 70.060 ms no-contention outlier. A fair scheduler change is not justified by the current short-run evidence.
- Wire the qualified tokenizer counter into the selected service profile and measure the Ollama-rendered chat template before enabling real-model requests. The initial measurement at commit `f66b411` found a 4,206-token continuity request against 4,096 context. The current branch removes duplicated project facts, trims optional world history earlier, and adds a full-request budget interface. The fixture is now below its provisional budget, but other world states remain unmeasured.
- Assemble release-bound independent containment review materials. Independent approval is a separate gate.

Production execution remains disabled. All current 06C fixtures are synthetic and use no model inference or GPU.
