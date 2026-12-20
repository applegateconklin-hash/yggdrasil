# YGG-046-05B Midgard viewing UI reconciliation

## Disposition

The reported regression is a stale installed release, not a regression in the intended 046-05b source. The running World Laboratory process serves the Assignment 044 release snapshot at `world-lab-044-b016c80-20261219`. That snapshot predates the Midgard workspace/feed integration in 046-01. The intended `codex/ygg-046-05b-resident-computing` source already contains the viewing layout and the later narrow-mobile correction.

No Vesper data, world selection, application service, shortcut, or installed release was changed. The live process remains the owner-installed 044 release. Production cutover was not part of this source reconciliation.

## Source comparison

| Source | Revision | Finding |
| --- | --- | --- |
| `codex/midgard-workspace-redesign-v2` | `4845d18e2e9082731d591600401208baaff4624d` | Workspace redesign and journal timestamps, followed by the standalone Test Lab link in Midgard Administrator. |
| `codex/ygg-046-05b-resident-computing` | `517f6ef79f0c1e97c04b26db898837cfd3f2acc0` | Intended integrated build. Its 046-01 source-convergence commit `85f4296` brought the workspace layout into this build. The current branch adds the integrated Test Lab, owner/world controls, and the 320 px mobile layout correction. |
| Installed release snapshot | `b016c8007ad5c617c8fce02c6da2902c9f0c4a8e` | The live web files match this pre-convergence release exactly. The release directory is a copied package rather than a Git checkout. |

The two named branches diverge at `72480d54c297d19d0e32cfbf426b05c4180c271c`. The 05b source contains the three-column observer layout, Events/Journal/Decisions feed, Resident/Place/Sky inspector, and mobile workspace/feed navigation. Its `web/index.html` and `web/style.css` contain these elements, and its `web/app.js` implements them. Its current CSS additionally stacks long world headings and the clock at narrow widths.

The V2 branch was not merged wholesale. Its latest Admin Test Lab change presents a standalone link, while 05b intentionally retains the integrated Admin Test Lab view and 046 resident-computing work. Cherry-picking the older layout commit produced overlapping changes in `web/app.js`, `web/conversation.js`, `web/mail.js`, `web/style.css`, and `web/world-manager.js`; inspection confirmed that the intended 05b tree already has the layout plus later behavior. The attempted pick was skipped with no source-tree change.

## Live served-asset verification

The running service was PID `61828`, listening on loopback port `8765`, launched as a Python module with `--empty-world-lab` and the installed 044 database. The release snapshot's `web/` directory is the source of the static files. GET requests to the live server were hashed as raw response bytes and matched the corresponding release files byte-for-byte:

| Route | Release asset | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| `/` | `web/index.html` | 5,528 | `1581dd02fc51826a6b3ffd97c92053355fae83c572e51bdff6c5e53419c598c2` |
| `/app.js` | `web/app.js` | 48,072 | `eb2d5a139233b1cc62642fc6a60920b5ae80216a851ba01650ac1953c1133f0f` |
| `/style.css` | `web/style.css` | 16,002 | `b590e50acd8d48f6da42cafebbab772903610805754acee4aae3e7a8b3b2e31c` |
| `/manifest.webmanifest` | `web/manifest.webmanifest` | 412 | `55b662783f8c2bf122d910df099916a381c6d84edba7f1a3eb8b99d903e33e94` |
| `/favicon.ico` | `web/yggdrasil.ico` | 83,067 | `cde60a2a189366f1452bc57666735104601fe657195417b0e4b4c62a320d417a` |

The live HTML title is `YGGDRASIL · Midgard`; the response is not the newer 05b HTML (which has the feed and inspector navigation). Authenticated API endpoints were not used for this read-only check.

On the intended 05b side, the primary viewing files are `web/index.html` (feed, inspector, world identity, and mobile workspace markup), `web/app.js` (feed and view behavior), and `web/style.css` (desktop three-region layout and responsive layout). Related supporting behavior remains in `web/conversation.js`, `web/mail.js`, and `web/world-manager.js`. Those files were left intact; no conflicting V2 code was copied over them.

## Intended-build browser verification

`tools/midgard_viewer_smoke.mjs` ran Chrome headless with GPU disabled against a temporary `LocalServer` created from the 05b source and a paused synthetic resident. No Ollama inference or production database was used. The browser report verifies a connected Observer view, all three feed tabs, all three inspector tabs, map and resident panes, and no page-level horizontal overflow at 1440, 1366, 390, or 320 CSS pixels.

Screenshots and the machine-readable browser result are under `evidence/046-05b-ui-reconcile/browser/`. They are synthetic qualification evidence, not a screenshot of Vesper's live installation.

Evidence SHA-256:

- Browser report: `d78c08249bd753c0f8cdb34b3636983782043ac9b551d52076a070f3238366bb`
- Desktop screenshot: `b12e68718e540107f142b87b5a3f63bdaa0e20caf90806d3e96b789c8e967002`
- Phone screenshot: `eb0542810f0cc273b60a8055d35d349371fa6deda92ed1e1fcd64dfd3e3f3b80`

## Changed files

No application viewing source was changed because the intended 05b source already contains the relevant view. This reconciliation adds only the repeatable browser smoke helper, this report, and its synthetic browser evidence. The live served files remain the 044 release until a separately authorized deployment.

The previous broader World Manager browser qualification helper was also attempted. It reached the 05b browser UI and progressed through profile, journal-policy, test-world, and matched-world controls, then timed out waiting for its “welcome letter disabled” creation assertion. That broader workflow is not claimed as passed here; the focused viewer smoke is the evidence for this assignment.
