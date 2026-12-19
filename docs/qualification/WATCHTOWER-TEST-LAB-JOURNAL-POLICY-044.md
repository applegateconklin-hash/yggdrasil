# Test Lab journal policy and reading event accuracy — 044

Engineering disposition: **PASS** for isolated functional qualification. Installed-release activation: **BLOCKED** pending Matthew's deployment approval.

Baseline: `4e184ab16c784e9559a288a2d36244e43d663bdb`. Engineering ran in the isolated `codex/world-lab-resident-controls-043` worktree. No installed-world database, owner run, permanent resident, or production service was changed. No GPU inference was launched.

## Implementation

- Each Test Lab arm records a versioned journal policy: Unlimited or 0–1,000 completed entries in a rolling 60-minute world-time window. Missing fields in older configurations retain the previous Unlimited behavior. The validated policy is part of saved configuration, run configuration, hash, fixture copy, live status, result, comparison report, action trace and CSV.
- The worker places each arm's policy in the disposable world's normal configuration. The existing `journal_allowance`, `offer` and `Actions.execute` code enforce the cap. The worker records each decision made while the journal action is unavailable, including the selected action and next eligible tick. A zero allowance has no next eligible tick.
- Fresh Test Lab fixtures have the new-world welcome-letter setting enabled. Both arms copy the same sealed source fixture before their own policy is applied. World Manager configuration export includes the current journal limit; reviewed Test Lab profile templates carry the arm's policy into newly created worlds.
- Reading events retain their original summary and details. New committed local-reading events record title, passage number and count, distinct passages encountered, percentage, and verified all-passages completion. Presentation adds a derived display label for opening, continuing, revisiting and completing. Old events show only metadata they actually contain. Observer, World Manager, embedded and standalone Test Lab feeds use the label; owner and Test Lab CSV exports include it alongside original event fields and UTC timestamp where recorded.

## Qualification

- Focused CPU checks: 63 tests passed, 2 skipped before the final targeted additions; later journal-policy and CSV tests passed separately. Action-engine checks cover zero and ten-entry caps, rejection, rolling expiration and restart. The new mock Test Lab test confirms both arms share the fixture SHA-256, retain distinct policies and include the welcome-letter setting. A zero-cap mock run records blocked journal opportunities and the subsequent selected non-journal actions.
- Full CPU suite: 284 tests passed, 2 skipped in 141.984 seconds. An earlier rerun exposed a fixture-setup race in an unrelated precommit deadline test. Its cutoff and delayed action were both increased to preserve the rollback check; targeted and full reruns passed.
- Actual installed Chrome headless browser connected to a disposable standalone backend. It imported a two-arm draft, displayed Unlimited and 10-entry controls, saved through the backend, started a six-decision mock comparison from the UI, and displayed its terminal run. Both arms completed 3/3 accepted decisions from the same sealed fresh fixture. The mock comparison confirms function, not autonomous behavioral effects.
- Published screenshot: `evidence/screenshots/test-lab-journal-policy-044.png`, SHA-256 `34c9c01b1351d5e8fc7a1c51b197342ea8766e0b02cdcdfff3d60f9e956e61a6`. Published sanitized mock and browser reports: `evidence/qualification/test-lab-journal-policy-044-mock.json` (SHA-256 `19cb358ea0c7fe3e7425b6be0b48a05803cb29b96d11899fcdd554fbb1fa7b9e`) and `evidence/qualification/test-lab-journal-policy-044-browser.json`. Complete disposable run files remain private under `evidence/runs/private/journal-policy-044-final/` (ignored by Git).

## Limitations and release boundary

The three-decision mock run did not exhaust the ten-entry allowance and is not evidence that a real resident would change behavior. The ordinary action engine and a separate zero-cap disposable run verified enforcement and blocked-opportunity recording. Historical reading events may lack total passages, progress percentage or completion evidence; these remain unavailable in presentation. No installed release was changed. Deployment requires separate owner approval and a protected-world maintenance procedure.
