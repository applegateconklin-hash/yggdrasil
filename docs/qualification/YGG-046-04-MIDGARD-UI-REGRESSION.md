# Midgard viewing UI source audit

## Finding

The reported regression is a stale installed release, not a regression in the current 046-04 source. The running world app at `127.0.0.1:8765` is release `world-lab-044-b016c80-20261219` (PID recorded in the private operator handoff). Its page serves the earlier two-column map/right-sidebar layout and a horizontally overflowed inspector tab strip. Its resident status readout showed Vesper as **Autonomy paused**. No pause/resume, world, or database operation was performed.

The current 046-04 source already contains the viewing layout: a three-region activity-feed/map/inspector workspace, Events/Journal/Decisions tabs, Resident/Place/Sky tabs, a mobile Workspace/Activity selector, the Matthew visitor label, and the current World Manager/Test Lab controls. The source assets are `web/index.html`, `web/app.js`, and `web/style.css`. A focused responsive correction in `web/style.css` now wraps the mobile mode navigation and stacks the world heading/clock below 380 CSS pixels.

## Branch comparison

- `codex/midgard-workspace-redesign-v2` is at `4845d18e2e9082731d591600401208baaff4624d`; its layout work is in `255524b925865ce7e1741e6bf045ca65012a4665` and `eaf87eff7ab7fcc1a8e019a6a03180b4a41d42cc`.
- `codex/ygg-046-05b-resident-computing` is at `b6bf067f39feb0e317487e3b34385047c3e17caf`.
- The two branches diverge from common ancestor `72480d54c297d19d0e32cfbf426b05c4180c271c`; neither is an ancestor of the other. The redesign branch's UI tree differs from the resident-computing and 046-04 tree in application, conversation, mail and world-manager modules, as well as Test Lab assets. Applying the redesign branch wholesale would drop current 046-04 integration and owner-facing functionality, including the integrated Test Lab mode. The 046-04 tree is retained as the intended candidate and the redesign is treated as a visual reference.
- The 046-04 and 046-05b branches share the newer UI implementation. Their `web/index.html`, `web/app.js`, and `web/style.css` were identical before this responsive correction, so the small CSS correction is being carried onto 046-05b without merging the divergent redesign branch.

## Verification

- Read-only process inspection identified the live app command as `pythonw.exe -m yggdrasil --empty-world-lab ... --port 8765`. The process was not restarted.
- A real Chrome headless capture of the running page at 1440×1100 showed the older release's two-column layout and horizontally overflowing inspector. This is the reported stale UI.
- A separate temporary, paused, empty database was served by the 046-04 source on port 18767. Real Chrome rendered the candidate at desktop 1440×1000 and phone 390×844. The desktop showed the activity feed, map, and inspector; the phone showed the workspace/activity selector. No Vesper data was copied or read for this candidate check.
- The isolated candidate was then measured in a real browser at 320 CSS pixels (document width 305 px) and 391 CSS pixels (document width 376 px). At both widths, all four mode controls fit in the viewport; at 320 px the world clock wraps beneath the heading. No page-level overflow hiding was added.
- For the installed 044 app, the response bodies for `web/index.html`, `web/app.js`, and `web/style.css` matched the exact release files served by PID 61828. Their response SHA-256 values were respectively `1581DD02FC51826A6B3FFD97C92053355FAE83C572E51BDFF6C5E53419C598C2`, `EB2D5A139233B1CC62642FC6A60920B5AE80216A851BA01650AC1953C1133F0F`, and `B590E50ACD8D48F6DA42CAFEBBAB772903610805754ACEE4AAE3E7A8B3B2E31C`.
- The earlier source-qualified 046-04 browser run is recorded in `evidence/046-04/browser-ui-final-9` at source commit `b503fe506ca564c69c4d6827e9f5f4aebd3cf163`. The focused mobile CSS adjustment was additionally checked in a real browser; it does not change application behavior or backend routes.
- The harness contained two stale assertions naming the visitor `Rigr`; they now use the owner-facing `Matthew` label. The full 046-04 CPU suite passed 343 tests with 2 Windows symlink-related skips before that test-string-only correction. The harness could not be rerun in this environment because Python Playwright is not installed; the direct Chrome smoke render above did run.

## Deployment boundary

The live UI still serves the 044 release. No production cutover was performed: the newer source remains a candidate, and the active Vesper world was left paused and untouched. Replacing the installed release requires the project's qualified release procedure and owner-authorized maintenance window. This report records the source/version mismatch and the verification basis; it does not claim that the installed app has been updated.
