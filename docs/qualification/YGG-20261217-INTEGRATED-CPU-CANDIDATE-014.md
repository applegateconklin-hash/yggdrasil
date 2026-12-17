# INTEGRATED-CPU-CANDIDATE-014

Scope: isolated functional integration only. Parent `f75a5c942bbb6ecfbeca8ea475eafc66842c2517`; common comparison anchor `72480d54c297d19d0e32cfbf426b05c4180c271c`.

## Source map

| Source | Integrated paths | Resolution |
| --- | --- | --- |
| Memory 002/010/013 ending `f75a5c9` | Existing `cognitive.py`, `simulation.py`, memory tests | Retained as parent, including post-union direct-cue scoring. |
| Frame 003/008 ending `ac23777` | `cognitive.py`, `simulation.py`, `tests/test_frame_bounds.py`, two historical reports | Applied only accepted runtime deltas. The `cognitive.py` patch import hunk conflicted textually with memory 013; manually transplanted `FRAME_BYTES` and exact UTF-8 size guard without changing memory retrieval. Scheduler/overflow delta applied cleanly. |
| Project provenance F4 `3cc0cc9` | `actions.py`, F4 assertions appended to `tests/test_cognitive_workspace.py`, F4 report | Applied accepted source delta. Existing memory tests retained. |
| Archive receipt F2 `ca70e8b` | `tests/test_archive_receipts.py`, F2 report | Mock tests and report only; no Archive scheduler. |
| Making fixture `bd42124` | `tests/test_making.py` | Already in parent, unchanged blob `2458474c3cc3225b958fa8b01713a3b24a19894c`. |
| This integration | `tests/test_frame_bounds.py` | Added combined memory cue, oversized optional recall, pending visitor and legal-offer fixture. |

Source-attributed commits precede this report: `bfff748ca359c80a3651b3fe86820845dbd3a778`, `a825b51061f52db04cc68fa1058c91b8e9be30f2`, `d9d85cbbccc79e0aa434d9c6465e6e80fdce0a6f`, `df8b8047d71108162b48c4c9bb4db71f76c36fee`.

## CPU evidence

- Accepted frame tests 5/5, F4 cognitive workspace tests 13/13, Archive receipt plus making tests 10/10 passed before the combined fixture. The combined fixture passed 1/1 after normal controlled awakening supplied a complete identity.
- Full quiet CPU discovery retained all 26 test modules in the expected union. First run: 143 tests in 52.952 s, one `WinError 10053` localhost connection abort in `test_browser_independent_http_and_origin_boundary`; the failed log is preserved. That single test then passed in isolation. Full rerun: **143/143 passed in 53.361 s**. Private logs: `data/qualification/integrated-cpu-candidate-014/full-cpu-tests.txt` SHA-256 `529E377CCC4865F5D93A75CEEF48727E0BD2DA44DAEBD6080B6B71C75807BA2D`; `full-cpu-tests-rerun.txt` SHA-256 `EC6EDC3D828B6457CBCDB24360C2B06CF89A182ED6F945BBEF6D604F17C680E5`.
- `python -m compileall -q yggdrasil tools tests`, `git diff --check`, exact making blob and test roster comparisons passed. No migration file changed. All seven cognitive switches remain false by default.
- The new combined fixture verifies that a direct visitor cue recalls the witnessed memory, the pending message and all supplied legal action keys survive, and the encoded observation and derived frame remain within their exact byte caps.

The first combined-fixture attempt failed with `KeyError: interest` because the fixture created a partial identity dictionary; it was corrected to use the ordinary `awaken` action. This was a fixture setup error, not a product change. Both this negative attempt and the localhost abort were reported to RIGR before retries.

## Boundary and disposition

No real model call, GPU, owner world, production service, migration, 005/009/012 deadline harness, or Archive scheduler implementation was used. The source candidate is **PASS for scoped deterministic CPU functionality**, pending independent RIGR review. Autonomous behavioral effectiveness and production acceptance remain unqualified; asynchronous Archive parity remains blocked pending its separate implementation.
