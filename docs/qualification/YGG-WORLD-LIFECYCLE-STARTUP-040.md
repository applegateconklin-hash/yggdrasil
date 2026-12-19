# YGG-WORLD-LIFECYCLE-STARTUP-040 qualification

**Disposition: BLOCKED for full-repository acceptance; lifecycle-scoped implementation and browser gates passed.**

## Source and scope

- Repository: `applegateconklin-hash/yggdrasil`
- Isolated branch: `codex/world-lifecycle-startup-040`
- Source baseline: `8cfbad462c689f7c19addf144e6db2669fe34eb7`
- No production world was started, changed, migrated, or deployed. No live model or GPU inference was used.
- The browser qualification and unit tests ran against temporary disposable databases and mock inference.

## Implemented

- Versioned startup profiles: Full Cognitive Workspace, Baseline, and Custom. Seven supported switches are separate from model/context/output/temperature/thinking settings. Habituation remains unavailable/off.
- Fresh, uniquely identified world creation requires an explicit confirmation, is staged before registry commit, starts without inherited memories, and records an immutable creation-time settings snapshot. A failed staged creation removes the unregistered candidate and leaves the selected world and source records unchanged.
- Resume selects a verified saved world without resetting it. Existing worlds do not have their settings changed or have profile snapshots silently reapplied.
- Completed Test Lab configurations can be reviewed as profile templates. Only validated cognitive/model settings and provenance are imported; the run's identity, fixture/world data, actions, memories and artifacts are excluded. Saving is a separate confirmed action.
- Clone remains explicitly BLOCKED: identity and event-lineage remapping do not exist, so copying a consistent database would create ambiguous resident provenance.
- Schema 16 adds nullable/empty-default startup profile metadata. The staged migration/preservation path checks original data and supported old schemas; no destructive migration was introduced.

## Qualification evidence

- Focused lifecycle, inference, staged migration and preservation regression: **37 passed**.
- Full CPU suite: **261 tests; 256 passed, 2 skipped, 1 error, 2 failures**. The skipped tests require Windows symlink creation unavailable to this account. The three failures are outside the lifecycle paths changed here and are not attributed to this assignment:
  - `tests.test_live_qualify.LiveDriverTests.test_driver_uses_v1_routes_catalog_and_a_live_visitor_turn`: driver reads fixture ID `book-lever`, absent from the current catalog; HTTP 400.
  - `tests.test_making.MakingTests.test_reading_pages_notes_and_authored_revisions`: expects at least 18 books, current catalog reports 10.
  - `tests.test_mimir_correction.MimirCorrectionTests.test_reading_can_revisit_or_progress_after_an_interruption`: expectation that page 2 is not offered as `read_unread` conflicts with the current action list, which exposes page 2.
- Actual installed Google Chrome, headless with GPU disabled, connected to an isolated live backend and exercised the World Launcher at 1440x900. It checked named profile save/select, seven-feature Full and Baseline presets, explicit Clone refusal, confirmed fresh-world creation, unique ID/empty initial resident state, Resume, and restoration of the original disposable selection.
- `tools.world_manager_qualify` verified the created database's seven enabled features and `qwen3.8:27b` setting, as well as preservation of the original disposable world's identity/history.
- No inference request was made. UI appearance was captured; no physical owner-world activation or production deployment was attempted.

## Evidence files

- Browser and backend qualification: `evidence/world-lifecycle-startup-040-final/report.json`
- Browser assertions: `evidence/world-lifecycle-startup-040-final/browser-report.json`
- Chrome screenshot: `evidence/world-lifecycle-startup-040-final/world-launcher-1440x900.png`
- Earlier browser evidence from the iterative harness (`evidence/world-lifecycle-startup-040/` and `...-browser-rerun-2/`) is retained; `...-browser-rerun-3/` also verifies the browser flow. The final run above adds named-profile save and clone-refusal assertions and is the definitive run.

## Operational limits

Use **Administrator → World Manager** to create or resume worlds. Profile settings are applied only to a newly created world. Test Lab results remain disposable until individually reviewed as a template. Clone is unavailable. Owner approval is still required before installing or using these functions against persistent resident worlds. The full repository suite must be reconciled before an overall PASS disposition.


