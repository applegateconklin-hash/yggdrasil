# YGGDRASIL V1 Foundations

**For Rigr’s approval · 14 December 2026 · Planning only**

Keep Vesper’s life continuous while expanding what he can encounter, make and share. One Windows backend will own the world. The Windows and Android views will observe the same resident, with explicit ways to enter, correspond and return later. Closing either view will leave that world running.

**Decision requested** — approve this plan and activate Goal mode for YGGDRASIL-V1-FOUNDATIONS. That releases M00–M10 development and qualification on isolated copies. Production activation, private networking and physical device checks have separate controls in [Decisions](DECISIONS.md). No routine milestone sign-offs.

| Start here | Purpose |
| --- | --- |
| [Requirements](REQUIREMENTS.md) | Behavior, scale, design interpretation and scope by milestone |
| [Preservation and release](PRESERVATION.md) | Migration, backup, maintenance, cutover and rollback |
| [Decisions](DECISIONS.md) | Authority, dependencies, exposure limits and security design |
| [Acceptance](ACCEPTANCE.md) | Required tests, performance budgets and evidence |
| [Progress](PROGRESS.md) | Live register, dependencies and restart point |
| [Handoff](HANDOFF.md) | Release record to complete with observed results |

## Repository assessment

The inspected Windows checkout was clean on `main` at `392d0f3b9aaea87469845c4241225fa1565b8be5`, matching origin. The [Genesis report](../../../evidence/README.md) landed at `9a47a7cd70bc545dbb5cf283aa3d20655c2b1ba4`. The [desktop report](../../../evidence/desktop/README.md) qualifies runtime `e3aa2e4cda23fe849a4c2daaaa75157aca9d83c8`. A fresh fetch found only main and the design branch. The single worktree, stash list, source files and reachable history showed no separate GOAL-003 implementation. Recheck before implementation in case that changes.

The design tip `d61fbffe0524f860c0d4d07a45873f037458c6a9` was a direct child of main containing only the four approved [reference files](../../design/midgard/visual-references/README.md). A fast-forward preserves them exactly. The [founding map](../../design/midgard/visual-references/founding-region.svg) informs the outer landscape. The [Birch Crossing map](../../design/midgard/visual-references/birch-crossing-expansion.svg) matches Genesis with the garden southwest and Foundry southeast, resolving the earlier map’s reversed lower pair. Keep these locations and the southern arrival route. The [catalogue](../../design/midgard/visual-references/flora-fauna.md) guides original artwork. Determine walkability from tested geometry.

### What to retain and what must change

| Inspected component | Existing behavior | V1 change and risk |
| --- | --- | --- |
| [Desktop](../../../yggdrasil/desktop.py), [server](../../../yggdrasil/server.py) | Known Folder shortcut, Pythonw, isolated Chrome app profile, local Ollama preflight, protocol 1 readiness with PID and path hash | Preserve launch and reconnect. A path hash identifies a path only. Check deployment, schema and world identity before connecting or launching. Prevent accidental fresh worlds. |
| [Storage](../../../yggdrasil/store.py) | Six schema-1 tables, one JSON state row, WAL, foreign keys, transactional actions, verified SQLite snapshots, process locks | Add ordered migrations, stable ownership and separate indexed history. Snapshot discovery currently shares a directory among sibling DBs. Restrict restores to the correct lineage. |
| [Simulation](../../../yggdrasil/simulation.py), [inference](../../../yggdrasil/inference.py) | Monotonic tick, one scheduler, inference outside transactions, epoch invalidation, retry/backoff and local weight checks | The scheduler waits during generation. Give nature and movement their own deadlines. Preserve backoff, cancellation and one model in flight across checkouts. |
| [World](../../../yggdrasil/world.py), [actions](../../../yggdrasil/actions.py) | Six named places, eleven objects, five routes through a hub, room/path collision and validated structured choices | Expand actual walkable space. Place currently changes at departure. Resolve mid-route position before local perception or interaction. Validate proposal against both the observed offer and current state. |
| Memory and knowledge | Four latest plus up to four ranked memories from 128, profile entries capped at 16 per category, eight original [readings](../../../yggdrasil/knowledge.py), storage and visitor conversation | Index older experience, paginate choices and resources, record discrete revisions. Filter global visitor events and hidden changes before assembling prompts. |
| [Web client](../../../web/app.js), [Canvas](../../../web/world.js) | 1156 × 800 cached scene, fixed follow zoom, keyboard and direction pad, state polling every 900 ms, client clock advancing a minute per three seconds | Replace fixed scene bounds and clock with viewport chunks and server time. Split private records out of general snapshots. Current mode tabs and visitor query flags provide no enforceable access control. |
| [Tests](../../../tests), [qualification tools](../../../tools) | 18 Genesis and 7 desktop tests, mock browser, live integration and GPU-sampling smoke runs | Retain regressions. Replace hardcoded map walks where necessary with equivalent assertions. Verify child identity before issuing test commands. Add device, migration, security, resource and endurance coverage. |

## Proposed runtime

1. **One writer.** A simulation coordinator serializes validated commands and short transactions. A monotonic scheduler advances routes and environmental state independently of generation. The single cognition worker takes an immutable observation, calls Ollama outside locks and returns a proposal with resident, epoch, decision ID and observed targets. Recheck prerequisites on commit. Advancing a butterfly must not invalidate every proposal.
2. **One spatial model.** Use a versioned region with integer tile addresses, fractional actor positions, layers, footprints and 16 × 16 chunks. Store generator version, seed, stable landmark IDs, instances and later overrides. Use a shared passability index and bounded A* for long paths. Validate each movement segment. Renderers get coordinates, trajectories, object properties and asset IDs without control of collisions or discovery.
3. **Separate time domains.** Persist simulation tick, environment checkpoints and route progress. Shared Sky reads civil time separately. Pause freezes simulated progress and invalidates pending decisions. Single-step has an explicit end point. Resume or restart can resync the sky without inventing missed activities. Preserve exact owner settings until an explicit change.
4. **Scoped views.** Version role-specific snapshots, chunk manifests and cursor-based detail endpoints. Keep same-origin polling initially, with revision numbers, bounded deltas, reconnect resync and interpolation only along accepted paths. Discard stale replies after role, world or generation changes. Cache static chunks by revision, cull offscreen content and keep private records out of persistent browser caches.
5. **Separate capabilities.** Maintain a resident action registry, owner commands, observer queries and administrator interventions. Knowledge, correspondence, environment, projects and pets expose typed operations to this boundary. Only a dedicated provider can fetch weather. Local and paired clients use the same domain checks. Future renderers can reuse the API, with optional elevation, facing, interior, animation and sound metadata.

## Delivery sequence

| Step | Depends on | Deliver and qualify before closing |
| --- | --- | --- |
| M00 | Plan approval and Goal activation | Baseline, private manifest, clone-only migrations, rollback rehearsal, launch safeguards, resource instrumentation and Genesis regression |
| M01 | M00 | MIDGARD geometry, shared navigation, discovery, migration of routes and viewport |
| M02 | M01 | Original reusable art, manifest, preview, legibility and performance checks |
| M03 | M01–02 | Persistent vegetation, wildlife and independent tick with a common environment contract |
| M04 | M00, M01, M03 | MIMIR local perception, bounded history recall, provenance and voluntary identity evolution |
| M05 | M00, M04 | Enforced roles, silent Personal Archive and read-only verification |
| M06 | M01, M04–05 | WATCHTOWER, paired mobile access, correspondence, live conversation pacing and farewell, foreground notices, scoped mobile Foundry delivery and device tests |
| M07 | M03–04, viewer | Shared Sky, simulated and manual alternatives, forecast, clock, lighting and optional audio |
| M08 | M01, M04–05, correspondence interfaces | Books, progress, revisions, projects, gifts, planting, crafting, proposal queue and shared Administrator Foundry deliveries |
| M09 | M03–04, M08 | Optional companion, actor isolation and shared scheduler checks |
| M10 | All integrated code | Final migration rehearsal, World Manager and cutover recovery, desktop and mobile Foundry regression, live Windows and Android evidence, endurance, operating guides and release verdict |

Work in this order. If a network, physical device, provider or GPU run is blocked, mark that gate and proceed with independent work. A blocked phone check does not hold up M07–M09. At each step implement, run full regressions and focused checks, fix, retest, sanitize evidence, commit and update the register. Record partial work accurately. Only close a milestone when its gates pass.

## WATCHTOWER conversation amendment

[Conversation Amendment 001](../../design/watchtower/CONVERSATION-AMENDMENT-001.md) applies in M06. The desktop and Android clients share durable physical conversation history and an expanded conversation view. Only the visitor session controls in-world presence. Track live turn state separately from general decisions and asynchronous mail. Implement a configurable 90-second default reply grace period, bounded typing presence, message idempotency keys and a participant/session revision for invalidating stale conversational proposals. Keep typing content on the device.

The **I have to go** command atomically records one neutral departure, clears embodied presence and live turn state, and returns control to Observer promptly. A lost connection expires to unavailable presence without recording an explicit departure. The action must preserve unresolved correspondence, history, Vesper's state and the independent environment. The M06 checks run again against the final revision in M10.

## Foundry material deliveries

[Foundry Mobile Materials Amendment 003](../../design/FOUNDRY-MOBILE-MATERIALS-AMENDMENT-003.md) adds one owner delivery workflow across desktop Administrator and a dedicated paired mobile capability. M06 covers authenticated access with narrowly scoped permission and isolation tests. M08 reuses the same inventory and stewardship records for both clients, supports the approved starting stock and verifies transactional receipts. M10 reruns delivery and authorization regressions on the integrated candidate. Actual remote Android operation stays pending while private connectivity is disabled. The V2 section is a future design backlog.

## Administrator World Manager

[World Manager Amendment 002](../../design/WORLD-MANAGER-AMENDMENT-002.md) extends the preservation path with named checkpoint metadata, multiple verified lineages, visible selected-world state and local Administrator controls. Use local selection metadata and an atomic activation record. Treat restart, rollback and fresh awakening as distinct operations. Stage new databases separately, verify identities and require confirmation for rollback and fresh awakening. Preserve archived worlds and restore selection safely if verification or startup fails. Maintain a single inference scheduler during restart and switch, and have the desktop launcher reconnect to the verified selected world.

The preservation and rollback checks extend M00. The controls use the Administrator boundary from M05. Implementation and end-to-end desktop qualification complete in the M10 integration sequence after the active development milestones. Existing production maintenance authority is unchanged.

## Immediate Internet Archive delivery

[Internet Archive Addendum 001](../../design/INTERNET-ARCHIVE-001.md) advances the external knowledge portion of M08. Finish the current milestone at a safe checkpoint, implement and qualify shared provider code, and then resume M10 and the World Manager work. Prepare a compatible Genesis branch if the same provider and reading interface can extend schema 1 without changing older records. Keep the owner backend on its current deployment until an authorized maintenance window.

Use Internet Archive's Advanced Search, read-only item metadata and verified public plain-text downloads. The application maps model-selected search keys to public bibliographic terms. It never compiles queries from conversation, journals or other world data. Fetch on a bounded background queue and keep progress, notes and citations transactional and local. Separate fetched passages from resident interpretation.

## Release strategy

Use a separate V1 development worktree and branch off the reviewed planning commit. Keep the installation checkout and shortcut stable during development. Publish reviewed, scoped commits to the existing origin. Reserve the tested runtime commit for qualification and add evidence in a subsequent documentation commit. Verify the runtime diff, remote hash and clean status before handoff. Keep a release candidate on its branch if mandatory gates are blocked. Coordinate any main-branch update affecting the installed runtime with [controlled activation](PRESERVATION.md). A qualified release can remain staged pending that window.

The final handoff must distinguish software qualification, publication and the owner’s actual deployment. After V1, prioritize longer behavioral and retention studies, accessibility and performance improvements, then evaluate richer interiors and a new renderer. Additional autonomous residents require a separate assignment.
