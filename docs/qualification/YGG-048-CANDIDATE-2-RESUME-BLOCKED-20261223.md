# YGG-048 candidate .2 continuation checkpoint — 2026-12-23

Overall gate: **BLOCKED**. Candidate .2 remains outside production. No live comparison was staged or resumed in this continuation, and no GPU resource window was booked.

## Preserved checkpoint

The CPU-only `tools.continue_048_live` verifier passed against the immutable 30,057,942-byte incident archive, SHA-256 `09503463d7465012b1804469d5a58e806ebdf91eb44978b39a6a022ea22aacd2`, the candidate .2 release package, SHA-256 `3e526749e996cabdd30c1d7c5e326ba6e7bdd07ad3a3bd2641fc268967beafc8`, and the clean source checkout at `648ccd1866a28da275c987ac4df4866b1b566051`. It verified **15 complete arms** and **545 remaining arms**. The sole interrupted arm, `unscripted` seed 1 `H_combined`, has 21/100 committed post-seed decisions, 21 matching trace rows and 22 wire requests. It is separate from the 15 complete arms. The original archive and failure records were not changed.

Remaining work is `unscripted` seed 1 H, `unscripted` seeds 2–4 A–H, and seeds 0–4 A–H in each of the other 13 scenarios listed in the [corrective checkpoint](YGG-048-CANDIDATE-2-CORRECTIVE-CHECKPOINT.md). The 1,500 accepted decisions in complete arms and 21 in the partial arm leave **5,079** accepted decisions to reach the planned 6,600.

## Throughput estimate

The sealed run began at 17:30:11.641229 UTC. It reached the failed inference at 18:15:35 UTC after 1,521 accepted post-seed decisions. This yields about **33.5 accepted decisions per minute** over approximately 45.4 minutes, including initial model startup, arm setup and the beginning of the failed request. At that rate, 5,079 further accepted decisions would take approximately **2.53 hours**. Successful recorded inference requests averaged approximately 1.79 seconds, also implying about 2.52 hours of request time at the observed mix. These are estimates from two unscripted seeds, not a guarantee for the 520 short-scenario arms or populated worlds. A future window must allow fixture and arm overhead, failures, evidence sealing and resource release before its absolute cutoff. Only arms that fit the actual coordinated window may be run.

## GPU health gate

`nvidia-smi --query-gpu=uuid,name,memory.used,memory.total,utilization.gpu --format=csv,noheader` was attempted at **19:42:59.552697 UTC** and **19:44:42.773254 UTC**. Both exited 1:

```text
Unable to determine the device handle for GPU0: 0000:01:00.0: GPU is lost.  Reboot the system to recover this GPU
No devices were found
```

The observed technical blocker remains unavailable NVML/CUDA access to the RTX 4090. These checks do not establish the initiating cause. No device reset or host reboot was attempted, since either could disrupt owner activity. Repeated successful `nvidia-smi` checks and a bounded isolated Ollama request are still required before a new run. Calendar and competing-workload checks and a newly coordinated exclusive reservation must follow a healthy device check and precede GPU execution. The previous resource window was released after the interruption; its authorization is not reused.

The next execution must use the verified `tools.continue_048_live --execute` procedure, a new output directory and absolute UTC cutoff, retaining the sealed archive unchanged. It must checkpoint each complete arm and keep partial arms distinguishable. Full-run failure, rejected-operation, context, behavior and spontaneous-significance audits—and a production-readiness decision—remain pending the 545 arms. Sable, Vesper and the installed application were untouched.
