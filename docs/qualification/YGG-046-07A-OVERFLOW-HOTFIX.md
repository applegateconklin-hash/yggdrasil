# YGG-046-07A installed-release overflow hotfix

Status: isolated candidate. Production installation and Sable resumption remain disabled.

## Source and reported incident

The candidate branches from installed `046.07a-history.2` source
`01e8a3d3e36b5bc5807ff3e58d41a47b91e51532` (schema 18). The RIGR
workbook reports Sable events 3622–3807 as 186 consecutive pre-inference
`observation_overflow` failures: 7,374 UTF-8 bytes against a 7,296-byte cap,
54 legal offers, no pending message. These are coordinator-reported figures;
this qualification did not read Sable's database.

## Isolated reproduction and correction

Run `python -m tools.qualify_046_overflow_hotfix
evidence/runs/ygg-046-overflow-hotfix/production-shaped-frame-v3.json` from the
candidate worktree. The tool extracts only the encoder function from the exact
installed Git commit, constructs a disposable schema-18 resident/world, and
compares installed and candidate packing. It never opens the installed database.

Two fixtures serve different purposes:

* A **numeric boundary** fixture uses an explicitly synthetic activity note. It
  reproduces the reported 7,374/7,296 bytes and 54 legal action keys, but is
  not evidence of Sable's exact section composition.
* An **offered-object mechanism** fixture produces 54 genuine legal actions
  from the action offerer. Long synthetic object IDs cause the installed packer
  to fail at 7,297/7,296 bytes after all existing trim stages. The candidate
  packs it to 7,059 bytes and retains all 54 action keys. Those deliberately
  long IDs are a stress case, not a claim about Sable's IDs.

In a controlled disposable decision, the installed encoder fails before the
model provider is called. Retrying that same state with the candidate completes
an `idle` action; the provider receives all 54 offers and the resident identity
is preserved. This tests the recovery mechanism, while a real installed-world
replay remains unavailable under the live-database access prohibition.

The fix adds progressive display-label shortening after existing optional
sections are trimmed. Legal choice IDs remain intact. If even this cannot fit,
two identical overflow failures pause the resident and retain an error for
owner intervention, instead of retrying indefinitely. WATCHTOWER emits a
specific private-safe owner-intervention alert with a recovery instruction.
The schema and persistent resident records are unchanged.

Tests cover exact 7,295, 7,296 and 7,297-byte boundaries, the reported numeric
fixture, genuine 54-offer overflow and next decision, two repeated failures
with automatic pause, and alert deduplication/privacy.

## Completed isolated qualification

`tests.test_frame_bounds`, `tests.test_notification_center`, and
`tests.test_world`: 35 passed. The controlled replica recorded the installed
encoder's 7,297-byte failure before any provider call, followed by a candidate
decision with 54/54 offers, one valid `idle` action, and unchanged resident
identity. The separate numeric fixture reproduced 7,374/7,296 bytes.

`tools.release_switch_qualify` passed using installed source `01e8a3d3` and
candidate `fec833ce`: interrupted activation recovered to prior-release
readiness in 1.44 seconds; backup restore reached prior-release readiness in
1.94 seconds; rollback correctly refused to hide a new authored document and
that document reopened after candidate restart. The local model fixture made
one decision. Both worlds were disposable.

The immutable candidate archive is
`evidence/runs/ygg-046-overflow-hotfix/YGGDRASIL-046.07a-history.2-hotfix.1.zip`.
Its source commit is `fec833ce96c42e21c86095e04ac403b9222b5fc1`, SHA-256
`1740c006a05b43675eeb619cca6724e1bb4a134844fff79e6d3d6662944acd92`,
and size 13,901,136 bytes. ZIP CRC and all 212 manifest file hashes passed.
The remote development branch was fetched and verified byte-identical to this
tested commit. The package is staged only; no production switch was attempted.

## Release and recovery

Build only from a committed source revision with `tools.build_release` and
verify its manifest and SHA-256. Stage the package beside the installed release,
leaving the installed release and world untouched. Before an authorized switch,
stop the backend, verify the world identity and schema 18, and take a restorable
snapshot of the world and management databases. Start the candidate against a
disposable copy first; inspect `/api/ready`, verify resident identity and
observation preparation, and confirm the overflow counter does not repeat.

For an authorized production activation, use the release-switch journal and
health checks in `docs/release-packaging.md`; do not resume the resident until
the owner authorizes it. If the candidate fails before new resident activity,
switch the pointer back and restore the pre-switch snapshot if necessary. If
new resident activity exists, the release switch refuses silent rollback to an
older snapshot. Preserve both copies and recover or export the newer records
before any rollback decision. No schema downgrade is required for this hotfix.

## Limits

The exact numeric case is padded; the causal object fixture uses longer IDs
than ordinary objects. Neither establishes Sable's exact original frame.
The model-facing meaning of aggressively shortened labels has not been
qualified in a live world. The hotfix is a production-blocking reliability
correction that still requires owner-authorized installation and a guarded
post-install check.
