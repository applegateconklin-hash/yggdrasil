# YGG-046-07A integrated application checkpoint

## Source convergence

The integration branch is `codex/ygg-046-07a-unified-release`. It was based on
06A `9fc115da834c563cf5da297357ff8c9bf82adbbe`, with the 05B viewing source,
046-04 WATCHTOWER integration, the 07A release package/build identity, and 06B
`b39adacf65f5a5ee417c03b9ba6cb7b9ae311449` now reconciled. The 06B commit has
the same 06A parent. Its only source conflict was `yggdrasil/server.py`:
resource governance and the new compute service are both retained, and worker
options now combine the existing sky/research settings with compute settings.

The incoming 06B source includes the service-owned compute manager, world
worker wiring, authenticated owner inspection and action APIs, and its separate
`/resident-computing/` page. The Midgard Administrator now links to that page
under Ginnungagap. Test Lab, World Manager, WATCHTOWER and 05B viewing source
remain in their existing workspaces.

## Verification

- Full CPU suite: `python -m unittest discover -s tests -q` — 362 tests, 2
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
- Extracted source package smoke: the then-current pre-06B package started on a
  disposable empty World Lab database and reported version `046.07a` and its
  exact manifest revision. A refreshed package must be built after the
  integration commit.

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
resident program execution. Runtime bootstrap and opt-in launch requirements
must be included in the operator handoff.

This is an integration checkpoint, not a 07A release verdict. Still required:
refresh and test the package from the integrated commit; rehearse upgrade and
rollback against disposable schema-18 worlds; complete the broader route/control
and responsive browser audit; and record the final published branch/read-back.
No installed release cutover is authorized by this report.
