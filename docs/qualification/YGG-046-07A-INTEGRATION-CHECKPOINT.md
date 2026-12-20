# YGG-046-07A integrated application checkpoint

## Source convergence

The integration branch is `codex/ygg-046-07a-unified-release`. It was based on
06A `9fc115da834c563cf5da297357ff8c9bf82adbbe`, with the 05B viewing source,
046-04 WATCHTOWER integration, the 07A release package/build identity, and 06B
`b39adacf65f5a5ee417c03b9ba6cb7b9ae311449` reconciled. It also includes the
latest 06B evidence commits `aaed9b8dcae4cd3a2399c4f5be0eb47699701dcd` and
`9aaef4e43fc3c1e9a10fca4ddd3b120fc7fbf15b`. The 06B commit has the same 06A
parent. Its only source conflict was `yggdrasil/server.py`:
resource governance and the new compute service are both retained, and worker
options now combine the existing sky/research settings with compute settings.

The incoming 06B source includes the service-owned compute manager, world
worker wiring, authenticated owner inspection and action APIs, and its separate
`/resident-computing/` page. The Midgard Administrator now links to that page
under Ginnungagap. Test Lab, World Manager, WATCHTOWER and 05B viewing source
remain in their existing workspaces.

Source presence was checked directly across the integrated files and prior
acceptance records:

| Work | Integrated capability and evidence |
| --- | --- |
| 046-01 | Midgard/WATCHTOWER contracts, access boundaries and source convergence; [`YGG-046-01.md`](YGG-046-01.md) |
| 046-02 | Independent WATCHTOWER management, world review and standalone Test Lab controls; [`YGG-046-02.md`](YGG-046-02.md) |
| 046-03 | Concurrent registered worlds, per-world lifecycle/status, resource visibility and notifications; [`YGG-046-03.md`](YGG-046-03.md) |
| 046-04 | Remote WATCHTOWER administration and shared host resource admission; [`YGG-046-04.md`](YGG-046-04.md) |
| 046-05B | Midgard viewing layout with Events/Journal/Decisions, Resident/Place/Sky and responsive behavior; [`YGG-046-05B-VIEWING-UI-RECONCILIATION.md`](YGG-046-05B-VIEWING-UI-RECONCILIATION.md) |
| 046-06A | Isolated resident-computing/WASI service and project continuity; [`QUALIFICATION-046-06A.md`](../design/ginnungagap/QUALIFICATION-046-06A.md) |
| 046-06B | Authenticated owner computer inspection/game API, owner workspace, tokenizer counts and actual process-restart evidence; [`QUALIFICATION-06B.md`](../design/ginnungagap/QUALIFICATION-06B.md) |

## Verification

- Full CPU suite after the 06B evidence integration: `python -m unittest discover -s tests -q` — **362 tests, 2 skipped, 0 failures**. The two skips are the Test Lab redirected-path cases;
  this Windows account cannot create the symlink fixtures. The containment
  refusal tests that do not need symlink creation ran and passed.
- Focused resident-computing/WASI, service, concurrent worker and owner-page
  checks: 8 passed, 0 skipped, 0 failures, using the pinned project-local
  CPython-WASI bundle from the 06B worktree. The bundle passed the runtime's
  pinned digest checks.
- Chrome headless browser smoke: Observer, three feed tabs and three inspector
  tabs rendered; no page-level horizontal overflow at 1440, 1366, 390 or 320
  CSS pixels; Administrator link opened the resident-computing page; the page
  obtained an Administrator session and reported an empty running-computer
  inventory truthfully. No Ollama or production world was used.
- Final package built twice from `f68bf1445a86a4d882126a768bdd90407d668015`:
  both files were 13,880,695 bytes with SHA-256
  `bf005d9ab1ec514b96f099fd564d1e8b26584f9549b8cf6c82dd463290ae0d40`.
  An extracted copy started in empty-World-Lab mode on isolated ports and
  reported schema 18, no selected world, and no resident. Chrome opened the
  packaged app, verified the empty registry and 100-book inventory, and
  created one disposable TEST world. It exited cleanly without resident
  inference or GPU use.
- Separate installed-Chrome World Manager qualification verified profile
  save, cognitive-profile switching, journal allowance, fresh and matched
  world creation, welcome-letter OFF, resume, return to the original fixture,
  and confirmed disposable-world deletion. No page-level horizontal overflow
  at 1440, 768, 390, or 320 CSS pixels.
- Separate actual-browser Test Lab qualification imported and saved a
  two-arm configuration, started the mock run from the UI, displayed its
  terminal state, and reported `COMPLETE` with per-arm journal limits
  Unlimited and 10. The backend exited cleanly; no worlds or GPU inference
  were used.

## Browser evidence

The report and screenshots are in [`evidence/046-07a/`](../../evidence/046-07a/).

| File | SHA-256 |
| --- | --- |
| `browser-report.json` | `B3757E711ACF05BF951EFE5533D779A51E765C2C200443118620D5F04DAED53C` |
| `observer-1440x900.png` | `265CB2F23CB84D2018546F184EF1E9BB4AE5E9AC671B8F37A8F83ABDEF302BF5` |
| `observer-390x844.png` | `C3F0D469A04E5426DC708E9A2C52ECB8CBA15F81D51D3B287937C13653CC998C` |
| `resident-computing-admin.png` | `645E794A168356494AD7FD284A4D1A8DF676F7E83C4E6160ACC278CBEAD18736` |
| `world-manager-browser-r5/browser-report.json` | `4651D57D92ED041D83DA071BA6BED3F8B58189190ED417A7063D0F8AE585E5D9` |
| `world-manager-browser-r5/report.json` | `C929FCEBB9FC1E4769BD2F5EF8197C0A2353CB8B13765DF9D8D68A0ED5582CB4` |
| `world-manager-browser-r5/world-launcher-1440x900.png` | `7317BD2AFC3D018AADF093BCA315EE7B534D3F7E35AC37B7B7E2AE5955174565` |
| `world-manager-browser-r5/world-launcher-390x844.png` | `6D4991B50ADE392A18EF722214ADFE5C4E179BA28E51E22144ED890A80DCDF96` |
| `test-lab-browser/browser-report.json` | `A37801ABAF9ED0458DDA439B36C502CDEB4396DFD0F439854A9A4FE6EBC23C43` |
| `test-lab-browser/mock-run-report.json` | `C16F8B975E3E0BC77BFFECD03F2355E3309A7E5E1F39E3076E4DD1DB55EB7CA2` |
| `test-lab-browser/backend-report.json` | `8562250629CE0751DD7EBF896D39F0A95BEA9BE483F99869EFCC54867711333D` |
| `test-lab-browser/test-lab-journal.png` | `714A38D5ACC8688BEF9120654B8F863957B4FE9C7A22D5EC51538F8AD3B9A7F1` |
| `package-browser/browser-report.json` | `D3C37AACA9C3F51A904E88492F77835B22A7E7BCBA3049EBA1E219E793ADE72C` |
| `package-browser/backend-report.json` | `BDA817636EC0B43A673F8A71CF6C6A7ECE6A9C9FAEF0BACD2F593C42D6E0486D` |
| `package-browser/package-report.json` | `E753F47FB4882F4727A01A1FD7871A034A570C9EFCFB42D5E68EE3412E4539BB` |
| `package-browser/empty-world-created.png` | `EA3C61108146D2C4D904E8D3F411860D6874CF79E4A4270CEB96BB3700014E9B` |
| `package-browser/release.json` | `D442433EC0B446DED0351166F033E8A684F1752278F8926999581631BF093874` |

## Boundaries and remaining work

The installed 044 release, its shortcuts, Vesper's database, and runtime were
not changed. `/api/state` was not independently verified because the service
correctly requires an application session; no unauthenticated workaround was
attempted. No GPU inference or real resident computer was
started. The WASI bundle is ignored/local test input and is not included in the
source-bound ZIP builder; normal release packaging does not silently enable
resident program execution. The package carries the resident-computing
bootstrap guide and tool source; enabling the service still requires the
pinned local asset bundle and an explicit disposable-lab launch flag.

### Installed launcher inventory

Read-only shortcut inspection found that desktop shortcuts `YGGDRASIL` and
`YGGDRASIL Fresh Awakening` both target the same installed
`Launch-World-Lab.pyw`; `YGGDRASIL Test Lab` targets that same release's
`tools/launch_test_lab.pyw`. None were changed. The private audit receipt is
ignored local evidence at `data/qualification/owner-local-release-audit.json`,
SHA-256 `eb640a362d8b9129586b12f4bd2101846286fe316cdfdd1c952ff98ff6d78f68`.

The integrated source and packaged empty-world/browser checks pass, and the
existing 046-04 authenticated administration/browser evidence remains part of
the source history. The integration branch has since been pushed and
independently read back at `eb2962cb74b2d71a2938f6a5a0c3622d1dda3037`.
Remaining release gates are the exact installed-044 upgrade/rollback
rehearsal and independent verification of the installed paused resident state
through an authenticated application session.

### Release-switch evidence and blocker

The disposable schema-18 release-switch rehearsal from 06A
`9fc115da834c563cf5da297357ff8c9bf82adbbe` to e07
`e07e7727764c5bd7b5a89a883f495eb7b2a47a99` passed in 20.56 seconds. It
recovered an interrupted switch and restored the prior pointer in 1.25 and
1.39 seconds; it preserved the prior world event head (4), retained a new
candidate journal event/document across restart, and refused rollback after
that new write. The synthetic report SHA-256 is
`73dd538c9e016bc4c03dee95c64e58c9644c84f6233eb928b69eb8b9600b1d55`. This
checks switch mechanics between two schema-18 source copies, not the installed
044-to-07A upgrade.

The running 044 process was observed read-only at PID 61828, port 8765, with
`/api/ready` reporting schema 17 and model `qwen3.8:27b`. It was not stopped or
modified. It starts with `pythonw -m yggdrasil --empty-world-lab`. The
`/api/state` endpoint correctly refused an unauthenticated request. The
installed release directory has no `release.json` and is not a byte-for-byte
build of the named `b016c80` Git commit. The installed runtime fingerprint is
`071c4e06a7b0e3eee9557bfc727dc152bc81ab13dfb86d366fb9deffed5b318e`; it did
not match the sampled source commits. The installed package has
`Launch-World-Lab.pyw`, while the current release-switch procedure expects a
shortcut to `Launch-Yggdrasil.pyw`. Exact local paths and the selected world
identifier are recorded only in ignored, local operator evidence; they are not
published with the repository.

The installed `Launch-World-Lab.pyw` itself hard-codes `data/world.sqlite3`,
port 8765, and Ollama port 11434, and invokes `python -m yggdrasil
--empty-world-lab`. It does not accept an isolated database/config path. The
current switch rehearsals depend on two separately addressable release roots
and databases, which explains why simply substituting this launcher in the
rehearsal would not qualify the installed cutover. A supported disposable
configuration path or verified consistent prior-release snapshot is needed
before the exact pair can be rehearsed.

The exact `b016c80` Git archive is not a viable prior-release fixture: its
library manifest SHA-256 is `af3855e47ba5168acbb9b729546d504f20f55ea391098b7335d52feb2293e9ba`,
while its code expects
`89fac2811d22d79f12b1eac3a5a344ca2c769a27200a5704d6c8160d42c01749`. Its
startup therefore fails the approved-library integrity check. A rehearsal
attempt using that archive stopped before launch for this reason. Earlier
rehearsal attempts also exposed and corrected synthetic schema-18 lineage,
welcome-letter, and actor-ID mismatches; no owner data was touched.

A targeted read-only comparison also hashed the installed `server.py`,
`migrations.py`, `world_manager.py`, `web/app.js`, `web/index.html`, and
`Launch-World-Lab.pyw` files. None matched the corresponding tracked file at
`b016c80`, `212aebc`, or this integration head (`Launch-World-Lab.pyw` was
compared with the source `Launch-Yggdrasil.pyw`). These six results support
the package mismatch diagnosis but do not identify the original build source.
The comparison did not read or copy the installed `data/` directory.

One earlier World Manager browser attempt also failed only because its
assertion expected a welcome-letter version of `1`; the created disposable
world correctly showed version `2`. The check was changed to assert the
disabled setting and verified it again against the saved startup metadata.
The final clean-source browser run passed. The package smoke first attempted
the already-owned Ollama port and was refused by the application's lease
guard; no inference occurred. Its successful rerun used an unused Ollama port.

Accordingly, the installed-release upgrade/rollback gate is **BLOCKED** until
the actual 044 package provenance and launcher contract are reconciled with a
disposable copy. The successful e07 same-schema rehearsal must not be
presented as that gate. No installed release cutover is authorized by this
report.
