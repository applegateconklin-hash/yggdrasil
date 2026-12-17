# Generated-material test regression — 17 December 2026

Assignment: YGG-20261217-MAKING-REGRESSION-007. Source:
`72480d54c297d19d0e32cfbf426b05c4180c271c`.
Scope: deterministic CPU fixtures only. No resident world, production service,
GPU, or inference configuration was accessed.

## Failure and cause

The first full run on the separate, dirty `codex/mimir-workspace` worktree
reported 124 tests and one failure:
`test_generated_material_gathering_and_invalid_stewardship` at
`tests/test_making.py:142`, `instance is None`. The seed from that
temporary database was not retained, so the exact failing seed cannot be
recovered. The pre-correction test created a new Store without a terrain seed,
then required a gatherable instance within 96 world units of one of the fixed
place anchors.

`initialize_region` derives an unspecified new world's terrain seed from
the first eight hexadecimal digits of its random world ID
(`yggdrasil/migrations.py`). `Habitat.populate` uses this seed to place
instances (`yggdrasil/ecology.py`). `making.close_sites` correctly returns
only unharvested, gatherable instances within 96 units of the resident's
actual position, and returns none indoors (`yggdrasil/making.py`). There is
no rule guaranteeing a gatherable instance at every or any place anchor.

A read-only deterministic scan of seeds 0–98 using the same generated habitat,
asset filter, place anchors and 96-unit distance found no eligible anchor
instance for seeds **5, 23 and 98**. Seed 0 has eligible instances, including
`deadwood-69` at East Bank. Seed 5 still contains gatherable instances
elsewhere in the world. This reproduces the failing precondition without
weakening collection legality. The original random seed is unknown, so its
specific geometry is unverified; the failure mechanism is demonstrated.

## Correction

The making test fixture now uses terrain seed 0, guaranteeing a generated
nearby instance under the existing world rules. The existing test still
performs collection, confirms duplicate rejection and the single inventory
increment, and tests invalid stewardship coordinates. A new test creates a
separate seed-5 Store and confirms that every fixed place anchor correctly
has no nearby collectable instance despite gatherable habitat elsewhere.
No collection radius, action rule or runtime world generator changed.

The unrelated cold-load forecast helper and its tests remain uncommitted on
`codex/mimir-workspace` for the separate harness assignment.

## Verification

- Focused: `python -m unittest tests.test_making.MakingTests.test_generated_material_gathering_and_invalid_stewardship tests.test_making.MakingTests.test_generated_world_can_have_no_material_at_place_anchors` — 2 tests, 0.333 seconds, OK.
- Full clean base plus fixture correction: `python -m unittest discover -s tests -t .` — 123 tests, 52.298 seconds, OK. This is not the earlier dirty 124-test run.
- An intermediate clean 123-test run also passed in 52.421 seconds. The final run followed the isolated seed-5 Store refinement.

The result establishes a test fixture defect. It does not claim that every
random terrain seed places material near a settlement anchor, nor does it
change that world design choice.

Disposition: **PASS** for the scoped deterministic fixture and regression.
