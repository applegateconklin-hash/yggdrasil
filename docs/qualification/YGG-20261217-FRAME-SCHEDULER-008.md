# Pre-inference scheduler overflow correction — 17 December 2026

Assignment YGG-20261217-FRAME-SCHEDULER-008. Exact parent:
`dfeb32cf066f796ee8641d6ec7c2ca82368c747a`. This corrects the
original FRAME-BOUND-003 submission, whose overall scheduler gate was
rightly marked **FAIL** by RIGR despite direct encoder tests passing. No
owner world, model, GPU, network service or production deployment changed.

The accepted deterministic making test fixture from
`bd42124c71c4872d96f716b4193c0e32293dccff` was applied first in a
separate test-only commit on this branch. The resulting
`tests/test_making.py` Git blob is exactly
`2458474c3cc3225b958fa8b01713a3b24a19894c`; no making runtime
code was imported. This avoids the known random terrain precondition in
the full regression.

## Verified defect and correction

The ordinary scheduler previously called `prepare_decision` inside a
transaction *before* its `try` around `run_decision`. An irreducible
observation overflow raised before that handler, potentially killing the
scheduler thread. A direct encoder unit test did not cover this path.

The scheduler now catches **only** `ObservationBudgetExceeded` around
preparation. The failed transaction rolls back. The prior in-memory
perception and visitor-seen flag are restored. The engine exposes the
measured byte diagnostic through the existing status/error field, records
one system `observation_overflow` event, clears busy state and applies a
60–180 second bounded retry delay while unpaused. Manual owner stepping
can recover immediately after admissible context is restored. Other
exceptions retain their former handling. The controlled driver likewise
restores its in-memory observations and rethrows the overflow, so it
cannot count it as an accepted action.

## Evidence

A deterministic ordinary scheduler fixture uses a real background
scheduler, real action offers, a pending visitor question, and injected
oversized authoritative text passed through the actual observation
encoder. After overflow it verifies the worker remains alive, status has
the measured diagnostic, busy is false, the resident event count and
stored tick are unchanged, prior perception is restored, the pending
message and reply offer were preserved, no provider call occurred and
exactly one system overflow event exists. After context is restored, a
manual step produces a real reply, clears the pending message and returns
status to ready. A separate controlled fixture confirms the explicit
exception, zero provider calls and resident actions, then a valid retry.
The existing byte-bound tests remain in scope.

- `python -m unittest tests.test_frame_bounds`: **5 tests, 0.348 seconds, OK**.
- `python -m unittest discover -s tests -t .`: **128 tests, 52.162 seconds,
  OK** on this branch including the accepted making fixture.

The overflow fixture is an injected failure scenario, not evidence of a
specific owner-world overflow. The current byte budgets remain heuristics
for model tokens. Behavioral and production acceptance remain separate.

Disposition: **PASS** for the corrected scoped scheduler and CPU regression
gate. The prior F1 FAIL remains historical evidence; it is not rewritten.
