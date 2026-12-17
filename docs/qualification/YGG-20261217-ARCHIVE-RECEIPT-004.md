# Controlled Archive receipt audit — 17 December 2026

Assignment YGG-20261217-ARCHIVE-RECEIPT-004, exact engineering baseline
`72480d54c297d19d0e32cfbf426b05c4180c271c`. Disposable SQLite
worlds and an explicit network-denying client only. No live Internet Archive
call, GPU work, owner-world access or production configuration change.

## What was proved

New deterministic fixtures exercise a resident-selected `ia_search` request
as a persisted queued job. They claim it using the same transactional state
change as `Research.run`, then invoke the actual `Research.accept` or
`Research.reject` methods with mock data:

- A successful receipt follows the inhabitant request in event order and is
  visible in the next controlled model observation. Duplicate acceptance
  produces no extra receipt or book.
- An empty result is a real completed receipt and creates no book.
- A temporary timeout queues a retry 25 virtual seconds after the failed
  attempt. A later permanent error produces one `archive_unavailable`
  event and no successful receipt.
- Restart requeues a running job. The old completion is ignored; the
  re-claimed job can complete once. Disabling access cancels a running job
  and rejects a late completion.
- In a byte-identical seeded job, the ordinary threaded mock worker and a
  manual controlled claim/receipt produced the same persisted result event,
  result IDs, book count and terminal job status. No external network path
  was used.

The first focused run had one test-fixture failure: it expected absolute
`next_at=25`, forgetting that the request occurred after about five seconds
of virtual time. The corrected assertion checks the 25-second *relative*
delay. The failed output was reported to RIGR before retry. No product
source change was required.

## Remaining boundary

`run_until_actions` still fails closed after an outbound action. It does
not deliver mock receipts on a virtual clock. An immediate manual receipt
after each decision would conceal a real semantic difference: the ordinary
worker may complete during inference or after a later decision. A complete
controlled driver must schedule claim, retry, completion and cancellation
at exact virtual boundaries, including in-flight inference, while preserving
ecology/activity order and hard cutoffs. That is a separate scheduler
integration, not proved by these tests. No accelerated Archive behavioral
trial or live-thread timing parity is claimed.

## Results and disposition

- `python -m unittest tests.test_archive_receipts`: **6 tests, 0.465 seconds,
  OK** after the reported fixture correction.
- `python -m unittest discover -s tests -t .`: **128 tests, 52.253 seconds,
  OK** on the clean branch.

Persisted receipt semantics under controlled manual delivery: **PASS**.
Accelerated asynchronous Archive qualification parity: **BLOCKED** pending
an explicitly scheduled virtual-time receipt driver and matched ordering
tests. Production acceptance: **BLOCKED**. This branch contains tests and
evidence only; it does not weaken the harness's current refusal.
