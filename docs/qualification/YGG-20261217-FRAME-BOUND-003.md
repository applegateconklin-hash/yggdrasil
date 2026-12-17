# Cognitive frame byte-bound qualification — 17 December 2026

Assignment YGG-20261217-FRAME-BOUND-003. Exact source baseline:
`72480d54c297d19d0e32cfbf426b05c4180c271c`.
Disposable CPU fixtures only; no inference, GPU, owner world or production
configuration was touched.

## Verified defects

`cognitive.project` formerly stopped trimming when the five removable
example lists were empty, even if `curiosity`, `learning` or `working`
still caused the derived frame to exceed 2,400 bytes. Its measurement used
default JSON whitespace, while `Simulation.encode_observation` actually
serializes compact JSON. The latter did not check its final size and could
return an observation above its computed byte budget.

## Correction

The cognitive frame now measures the same compact, `ensure_ascii=False`
UTF-8 serialization used by the overall observation. It trims examples,
then drops optional derived sections if needed. It never strips basis fields
from a retained record. The overall encoder can trim sampled opportunity
cards when prior reductions are insufficient. It preserves every exact
offered action ID and pending visitor message. If those and other
authoritative content still exceed the budget, it raises
`ObservationBudgetExceeded` with measured bytes, configured budget, legal
offer count and pending message count. The scheduler presents that bounded
diagnostic rather than silently passing an oversized prompt to inference.
No action becomes illegal and no cognitive switch is enabled.

The budget remains a **UTF-8 byte heuristic**, not an Ollama token guarantee.
No actual prompt-token or model-attention claim follows from these CPU tests.

## Tests

- `python -m unittest tests.test_frame_bounds`: 3 tests in 0.113 seconds, OK.
- `python -m unittest discover -s tests -t .`: 125 tests in 52.556 seconds, OK.

Fixtures exercise all cognitive switches together, individually and off;
700 distinct offered categories; multibyte Unicode; oversized memory,
opportunity and reading content; retention of every legal offer ID, pending
visitor message and source basis; and explicit failure for an irreducible
300-offer frame. The tests compare the actual compact UTF-8 serialization
against 2,400 bytes or the computed 7,296-byte overall budget. The
irreducible case is a deliberate negative gate: it must fail closed.

Behavioral effect, actual model tokens and production acceptance remain
unverified. Disposition: **PASS** for scoped CPU frame integrity only.
