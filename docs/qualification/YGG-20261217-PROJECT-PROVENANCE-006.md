# YGG-20261217-PROJECT-PROVENANCE-006

Verdict: PASS for the CPU functional gate. Behavioral effectiveness and production acceptance remain unqualified.

Source baseline: 72480d54c297d19d0e32cfbf426b05c4180c271c. Isolated branch: codex/ygg-project-provenance-006. The accepted deterministic making fixture is a separate test-only overlay (index blob 2458474c3cc3225b958fa8b01713a3b24a19894c).

## Verified finding and correction

A linked resident-authored project step could cite an earlier matching action as its completion. `Actions.execute` checked that the evidence was known and its choice matched, but did not compare its event ID with the step's creation event. The narrow correction requires a later event and verifies that the citing resident witnessed the matched inhabitant action. It does not change action availability, model context, intention order, learning claims, or resident preferences.

## Deterministic coverage

The new fixture rejects an inspection before step authoring, a different actor's inspection, an unrelated resident event, and an unavailable action link. It accepts a subsequent matching inspection. It verifies that a paused intention retains its step, an abandoned intention hides it without deleting history, reactivation restores visibility, a completed prerequisite is projected factually, and both step and citation survive restart. Every action in the positive path is supplied by the deterministic provider; this is functional evidence, not an autonomous behavior trial.

## Results and protection

Focused fixture: 1/1 PASS, 0.174 s. Full CPU suite: 124/124 PASS, 52.321 s, process exit 0. `git diff --check`: PASS. Full verbose output was display-truncated; the final test summary was captured. No owner world was opened, no GPU/model inference was used, and no production process or configuration was changed. No schema migration was needed.

Coordinator acceptance supplement: after database restart, the dependent step rejects the earlier valid inspection as stale evidence, accepts a new resident-witnessed matching inspection, and persists the new citation. Focused rerun: 1/1 PASS, 0.222 s. Full quiet rerun: 124/124 PASS, 51.590 s, exit 0. Complete quiet log: D:\YGGDRASIL\data\qualification\project-provenance-006\full-cpu-tests.txt (private, not published).

Final coordinator test supplement: the dependent step is now explicitly linked to `inspect:desk`; after restart the fixture checks that its persisted prerequisite status is `completed` and its linked expected choice is intact. It rejects the pre-authoring inspection and accepts a newly witnessed matching inspection. Focused 1/1 PASS in 0.213 s; full quiet 124/124 PASS in 51.966 s, exit 0.

Strict F4 restart supplement: after reopening, a previously completed action and a newly executed mismatched `idle` action both fail as proof for the linked `inspect:desk` dependent step. The test asserts exact unchanged `world.state`, event count, step status, evidence citation and update event after each rejected attempt. A subsequent matching observed inspection completes the step. Focused 1/1 PASS in 0.232 s; full quiet CPU suite 124/124 PASS in 54.226 s, exit 0.
