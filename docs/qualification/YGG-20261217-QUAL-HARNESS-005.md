# Accelerated memory harness hardening — 17 December 2026

Assignment YGG-20261217-QUAL-HARNESS-005, exact engineering base
`72480d54c297d19d0e32cfbf426b05c4180c271c`. CPU mock inference and
disposable worlds only. No Ollama generation, GPU reservation, owner-world
read/write or production change.

## Corrections

The December 17 GPU gate first stopped before comparison because its forecast
multiplied a one-time 59.3-second cold model load across 100 decisions. The
launcher now uses two warm samples for pair and per-arm forecasts and records
cold load separately. The helper is independently tested. The source-matched
uncommitted helper on the earlier `codex/mimir-workspace` remains untouched;
this branch carries the scoped implementation.

The inference deadline now precedes the clock-hour cutoff by 120 seconds.
Each chat request must begin with at least ten seconds remaining, checks the
primary endpoint for competing model residency, and receives a timeout no
longer than five seconds before the inference deadline. Both arms must fit
the warm-call forecast plus a 180-second pair allowance before preflight
admits the comparison; each arm is checked again before starting. An expired
arm deadline refuses before copying the checkpoint or calling a provider.
An interrupted arm records accepted count, error, partial JSONL action trace
and a result file before rethrowing for overall sealing.

The CPU dry-run helper executes two counterbalanced pairs in the order
off/on, on/off, each from the same SHA-256 checked sealed source with a fresh
provider and exactly 50 accepted decisions. It verifies the source is
unchanged. The controlled loop remains serialized; no overlapping resident
decisions are introduced.

## Functional evidence

Focused `python -m unittest tests.test_mimir_memory_gpu`: **5 tests, 4.795
seconds, OK**. Full clean `python -m unittest discover -s tests -t .`:
**127 tests, 56.747 seconds, OK**. Tests include an actual stalled local
HTTP response that timed out and was captured, forecast math, refusal before
arm creation, four 50-decision worlds with byte-identical starts and all
other configuration fields matched, unique committed event IDs, and a
three-action partial result after a deliberate cycle cutoff.

Private raw CPU dry run:
`D:/YGGDRASIL/data/qualification/mimir-memory-cpu-dryrun-20261217-180408`.
The four arm results were 50/50 accepted, with 50 mock provider calls each.
Its 27-file SHA-256 manifest was rehashed with zero mismatches; manifest
digest:
`76adf60c2589ef929c0dd8cac8cea8a387238ffd0c1138592e2e98e275933613`.
Mock choices were deterministic idle decisions. They prove harness mechanics,
**not** autonomous behavioral effectiveness.

## Next authorized-window proposal, not a launch

Use the production-matched Qwen digest and settings only after a new
coordinator assignment, calendar/resource clearance and a current
clock-hour reservation. The next diagnostic pair should counterbalance the
prior off/on order with on/off, start from a newly sealed and mutually
identical disposable journals checkpoint, and stop after 50 accepted
decisions per arm. Preserve actual request and action traces. The recorded
warm preflight maximum was 2.09 seconds; the new pair forecast is
`2.09 × 100 × 1.5 + 180 = 493.5 seconds`, excluding the already-paid
cold load. The previous cold load was 59.3 seconds. Budget about ten minutes
plus variability and verify at least 120 seconds of restoration margin
before the hour boundary. If current warm samples or competing work make
that margin impossible, refuse before the first arm. Stop for primary
Ollama residency, missed cutoff, insufficient decisions, invalid source
hash, or unclean release.

Before any larger integrated trial, add matched grounding and voluntary
intention fixtures with resident-authored records, actual route affordances,
reading progress and project evidence. Their action choices must remain
model-selected. A mock fixture must never be counted as behavior evidence.
The prior one-pair GPU result remains preliminary for its exact tested source.

Disposition: **PASS** for scoped CPU harness mechanics; GPU behavioral
qualification and production activation remain **BLOCKED**.
