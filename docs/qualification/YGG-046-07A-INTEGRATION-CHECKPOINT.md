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

## Verification

- Full CPU suite after the 06B evidence integration: `python -m unittest discover -s tests -q` — 362 tests, 2
  skipped, 0 failures. The two skips are the Test Lab redirected-path cases;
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
- Extracted source package smoke: the integrated package started on a
  disposable empty World Lab database, served the resident-computing page and
  JavaScript (HTTP 200), and reported version `046.07a` and exact source
  revision `e07e7727764c5bd7b5a89a883f495eb7b2a47a99` from `release.json`. Two
  independent builds were byte-identical: 13,863,630 bytes, SHA-256
  `3d36cdc87e9cfe8ea1d69f2d78a0f4cecf5fb0dfbf4de8bcffb3fbe9f29943ed`.

## Browser evidence

The report and screenshots are in [`evidence/046-07a/`](../../evidence/046-07a/).

| File | SHA-256 |
| --- | --- |
| `browser-report.json` | `B3757E711ACF05BF951EFE5533D779A51E765C2C200443118620D5F04DAED53C` |
| `observer-1440x900.png` | `265CB2F23CB84D2018546F184EF1E9BB4AE5E9AC671B8F37A8F83ABDEF302BF5` |
| `observer-390x844.png` | `C3F0D469A04E5426DC708E9A2C52ECB8CBA15F81D51D3B287937C13653CC998C` |
| `resident-computing-admin.png` | `645E794A168356494AD7FD284A4D1A8DF676F7E83C4E6160ACC278CBEAD18736` |

## Boundaries and remaining work

The installed 044 release, its shortcut, Vesper's database, and Vesper's
paused state were not changed. No GPU inference or real resident computer was
started. The WASI bundle is ignored/local test input and is not included in the
source-bound ZIP builder; normal release packaging does not silently enable
resident program execution. The package carries the resident-computing
bootstrap guide and tool source; enabling the service still requires the
pinned local asset bundle and an explicit disposable-lab launch flag.

This is an integration checkpoint, not a 07A release verdict. Still required:
complete the broader route/control and responsive browser audit; rebuild and
smoke the package at the final commit; and record the published branch/read-back.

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

The exact `b016c80` Git archive is not a viable prior-release fixture: its
library manifest SHA-256 is `af3855e47ba5168acbb9b729546d504f20f55ea391098b7335d52feb2293e9ba`,
while its code expects
`89fac2811d22d79f12b1eac3a5a344ca2c769a27200a5704d6c8160d42c01749`. Its
startup therefore fails the approved-library integrity check. A rehearsal
attempt using that archive stopped before launch for this reason. Earlier
rehearsal attempts also exposed and corrected synthetic schema-18 lineage,
welcome-letter, and actor-ID mismatches; no owner data was touched.

Accordingly, the installed-release upgrade/rollback gate is **BLOCKED** until
the actual 044 package provenance and launcher contract are reconciled with a
disposable copy. The successful e07 same-schema rehearsal must not be
presented as that gate. No installed release cutover is authorized by this
report.
