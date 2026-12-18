# WATCHTOWER Test Lab control and scale 034

Parent: `044f2bf345a525e3e7ac8b8b8da18b95cb595c1e`. Dispatch: `fcf1068420afcad753a63b2864821ca9bafb9a7d`, `docs/operations/dispatch/YGG-20261217-TEST-LAB-CONTROL-SCALE-034.md`. This is an isolated CPU/mock correction; no resident world, production installation, real Ollama or GPU trial was used.

## Implementation and red/green evidence

- The direct worker previously accepted a GPU config without the server and reached isolated Ollama startup. A bounded red test timed out after eight seconds; process inspection found no test-owned worker or Ollama still running. The worker now validates the typed config and refuses GPU before fixture or inference service creation. An invalid typed config is rejected at the same boundary. The server and GUI continue to reject GPU.
- Normal-speed pause previously failed to publish the paused state or check the cutoff inside its activity wait. The shared pause path now publishes `paused` at the boundary, checks cancel and absolute cutoff, and resumes only the remaining activity wait. Tests cover pause, resume, cancel and deadline expiry without starting another inference.
- The Test Lab target is 1–1,000 accepted decisions per arm, no more than 2,000 total. The preexisting fixed 031/032 launcher target remains capped at 200. Request timeout/retry, wall and simulated cutoffs, and full-record action/inference byte ceilings are explicit. If a ceiling is reached, the worker blocks the run and retains partial evidence without truncation.
- Focused Test Lab suite: 13/13 passed. The concurrent `compileall` and unittest processes briefly collided on `test_making.pyc` with WinError 5; this was a verification scheduling error, not a source failure. Bytecode compilation passed when rerun serially after regression. Both browser modules passed `node --check`; `git diff --check` passed.

## Sealed 2 × 1,000 mock comparison

Disposable run `e189f679f9c54feebec006e0139cee82` completed in 45.281 wall seconds. Both arms began from fixture SHA-256 `1463e8ebc01dc5897272b709d762b234b6fe01637035828da4957768b3c28236`. Each arm recorded exactly 1,000 qualified, 1,000 durable, 1,000 CSV, 1,000 action JSONL and 1,000 inference JSONL rows; neither arm recorded an extra decision. All 24 sealed manifest entries were independently rehashed with zero mismatches. Manifest SHA-256: `6a6684f60f3002ad5b2229398e9c785b7aac0acc51e1825738d1dc424e3efb78`.

The complete configuration, two copied worlds, traces, exports, results and manifest are retained in ignored private evidence at `evidence/runs/private/watchtower-test-lab-scale-034/runs/e189f679f9c54feebec006e0139cee82/`. Mock decisions are functional evidence only; this run says nothing about autonomous model behavior.

## Acceptance boundary

CPU/mock control and scale are qualified by the checks above and the full regression result below. Full WATCHTOWER Test Lab V1 remains **BLOCKED** for GPU execution because the application has no approved after-hours clearance method. No actual model run or physical phone acceptance was performed. Existing WATCHTOWER grants, production services and resident records were unchanged.

Full regression: **209/209 tests passed in 106.021 seconds**. The final added assertion that the prior harness still rejects a 201-action non-Lab target passed in the focused 13/13 rerun after the full suite; no production code changed between these two checks.
