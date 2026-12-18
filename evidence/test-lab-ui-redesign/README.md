# WATCHTOWER Test Lab UI redesign evidence

These screenshots were captured in Chrome 159 against the standalone server built from this worktree, using a disposable Test Lab database under the Windows temporary directory. The resident-world service and production databases were not loaded.

- `01-blocked-overview-visual-fixture.png` shows a synthetic `BLOCKED` status record in the disposable database. Its error string is a display fixture for the requested GPU-window message; no GPU experiment or measured forecast produced it. Timing and resource values are deliberately unavailable.
- `02-configure-feature-matrix.png` shows the editable default configuration, feature matrix, grouped advanced settings and non-sticky action footer.
- `03-evidence.png` shows the grouped evidence view for the synthetic blocked visual fixture. Only files present in its temporary run directory are downloadable.
- `04-completed-mock-run.png` shows an actual two-arm, three-decision-per-arm deterministic mock run launched from the browser UI. It verifies console flow only and is not behavioral or model qualification.
- `05-phone-overview.png` and `06-overview-1280x720.png` show responsive layouts.

Browser checks found no JavaScript exceptions, confirmed the mock readiness preview, and found no page-level horizontal overflow at 1440×900, 1280×720, 768×1024, 390×844, or a 720 CSS-pixel viewport used as a 200% zoom-width proxy. A physical browser zoom setting was not exercised.

The standalone launcher was also invoked with `--no-open` and reconnected successfully to the already-running API v3 Test Lab service. The redesigned candidate was not deployed to the owner's installed service. No real GPU or Ollama inference was launched.

## Test results and partial evidence

- Focused Test Lab suite: 27 tests passed; two symlink tests skipped because this Windows account cannot create the required test symlinks.
- Full CPU suite: 251 tests ran; 2 failures, 1 error and 2 skips. The unrelated failures are `test_making.MakingTests.test_reading_pages_notes_and_authored_revisions` (expects 18 catalog entries but the active catalog has 10), `test_mimir_correction.MimirCorrectionTests.test_reading_can_revisit_or_progress_after_an_interruption` (expects `read_unread` not to be offered), and `test_live_qualify.LiveDriverTests.test_driver_uses_v1_routes_catalog_and_a_live_visitor_turn` (tries to read removed `book-lever`). These conflict with existing library/MIMIR state outside this UI assignment; no such behavior was changed here.
- The first disposable mock UI run accepted three actions, then hit a transient Windows `PermissionError` while atomically replacing `status.json`. Its partial evidence is preserved under `%LOCALAPPDATA%\Temp\yggdrasil-test-lab-ui-038\.test-lab\runs\fd83d80270044c04af34062b3af30e24`. Bounded replacement retries were added and covered by a regression test. A subsequent two-arm UI mock run completed with 3 of 3 accepted decisions in each arm.
- The completed run's Evidence view exposed all 14 present outputs as downloadable and reported 7 absent GPU-only files as unavailable. Its Activity view displayed the 3 recorded events for Arm 1.
