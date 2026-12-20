# YGG-046-06A qualification and delivery status

## Source and boundary

Branch: `codex/ygg-046-06a-ginnungagap-foundation` (commit is recorded after final qualification). Verified parent: 046-03 commit `a179d20f278f69a63c94c9e795197727c1baf883`; exact 046-05B donor `b6bf067f39feb0e317487e3b34385047c3e17caf`; merge base `639383b59543a0e009dcd7c1fe227d9757cb7358`. See [source map](SOURCE-MAP-046-06A.md) and [versioned integration contract](INTEGRATION-CONTRACT-V1.md).

All qualification data uses disposable synthetic worlds/residents. No owner world, Vesper, Birch Crossing, GPU, real inference, production activation or system security change was used. The embedded WASI runtime assets were acquired and built locally using the pinned project bootstrap and are ignored by Git.

## Implementation evidence

- World Manager persists selectable `MIDGARD/DEFAULT`, `GINNUNGAGAP/VOID` and `GINNUNGAGAP/FRONTIER` definitions, configuration, seed and capabilities. Fresh-world flow preserves the selected Ginnungagap type and preset.
- World type drives place graph, objects, movement, local perception, offered actions and static world presentation. Ginnungagap does not inherit Midgard workshop, garden, companion or settlement actions.
- `GinnungagapComputerGatewayV1` uses Store-derived identity and a deterministic per-world adapter environment. Runtime incarnation changes across service restart and stays part of program operation attribution. No model request accepts identity/root/capability fields.
- Resident program creation, edits, run/input/output, errors, revisions and project facts use `ResidentComputeBridgeV1`; `ProjectStateV1` facts appear on explicit computer inspection with bounded recent execution, error, save, revision and lifecycle records. Ordinary observations use a compact computer summary and include the last full receipt only during a computing action.
- Python execution requires explicit disposable lab mode plus the injected digest-verified CPython-WASI/embedded Wasmtime runtime. Missing runtime returns `sandbox_unavailable`. No host Python fallback exists.
- Optional shared `HostAdmission` injection applies host, world and resident admission quotas. Three synthetic worlds were run concurrently: Midgard had no computer capability; Void and Frontier had independent projects/identities; World C restart left World B’s waiting program intact; a genuine World B runtime failure left World C’s newly restarted program intact. Admission counts were released at shutdown.
- Mock owner publication survives service restart in a per-world publication ledger. The selected immutable revision starts in a separate disposable environment with separate owner input/output/save. Resident source hash and `save-resident.json` remained unchanged after owner play. Authorization is the explicit mock test provider only.
- Guest snapshot publication now uses a SQLite savepoint. Injected synthetic disk-full during publication reports `snapshot_failure`, preserves the previous file hash and passes SQLite integrity check. Actual host-volume exhaustion remains untested.

## Genuine end-to-end run

Command: `python -m tools.ginnungagap.demo evidence/046-06a/end-to-end.json`.

The result is preserved in [end-to-end evidence](../../../evidence/046-06a/end-to-end.json), with a companion [offline world and computer debug viewer](../../../evidence/046-06a/end-to-end.html). The synthetic resident wrote and debugged actual Python under CPython 3.13.15 WASI, played an original text game through invalid input and multiple turns, saved game state, left the computer, completed 100 unrelated simulation actions, returned, recovered project/revision/save after service restart, resumed progress, edited source incrementally and saved a second revision. The mock owner then played the selected revision using a separate player environment and save.

The latest report records approximate cold interpreter startup and first-input response, service recovery and serialized observation bytes. The observation figure is UTF-8 bytes; tokenizer size was not measured. It is laboratory evidence only.

## Test results

- Focused integration and regression: **43 tests passed** in 35.636 s (`tests.test_ginnungagap`, world manager, world and welcome suites).
- Resident computing regression: **51 tests passed** in 112.742 s (`python -m unittest discover -s tests/resident_compute -v`), including genuine WASI execution, resource boundary, recovery, owner bridge, cross-instance admission and synthetic disk-full publication failure.
- Embedded Rust quota VFS: **4 tests passed**, 0 failed (`cargo test --locked --release`; 1m57s build, 0.02s tests).
- Full application CPU regression: **325 passed, 2 skipped, 208.095 s**, `python -m unittest discover -s tests -v`; output preserved in [full-cpu.log](../../../evidence/046-06a/full-cpu.log). The two skips are Windows symlink capability skips. All three initial migration-fixture errors were corrected by making historical rollback fixtures remove v18 state; their focused rerun passed 3/3.
- Browser compatibility: the offline debug viewer is generated; no browser rendering qualification has been performed.

The inherited 046-05B integrated CPU transcript preserves its raw `Ran 313 tests, 2 skipped` text. The corrected account is **311 passed, 2 skipped (313 total)**. The original log remains unchanged.

## Separate dispositions

| Area | 06A disposition |
| --- | --- |
| World type and preset configuration | Pass for V1 backend contract, persistence, selection and synthetic tests. A new authenticated owner administration UI is not included. |
| Adapter functionality | Pass for existing 05A/05B suite plus simulation-owned action adapter. |
| Genuine Python execution | Pass for digest-verified CPython 3.13.15 WASI with embedded Wasmtime 46.0.3 in explicitly enabled disposable lab fixtures. |
| Interactive programs and game | Pass for genuine end-to-end resident and separate mock-owner input/output, save and reload. |
| Persistence and revisions | Pass for tested source, game save, revision, bridge selection, service restart and mock publication continuity. |
| Resource enforcement | Pass for inherited guest/host/output/storage limits, shared injected admission and synthetic snapshot publication failure preservation. Actual disk-full and host-wide production admission are not verified. |
| Isolation qualification | Partial. Runtime controls and disposable probes are evidence; independent containment audit and broad adversarial review are outstanding. |
| Multi-world separation | Pass for the three-world synthetic concurrent failure/restart fixture with admission accounting. |
| Presentation | Pass for versioned static world/observation API and offline debug viewer. |
| Application integration | Partial; backend integration only. Authenticated owner UI/phone integration and Codex A’s active UI work are excluded. |
| Production readiness | Not accepted. No activation. |

## Remaining integration work

Recommended 046-06B scope: independent containment audit and actual bounded host-volume failure testing; connect injected admission to the accepted 046-03 multi-world service lifecycle; integrate the V1 definition and computer summary into the future owner administration/presentation surface without modifying Codex A’s live work; add an authenticated owner identity provider and end-to-end browser qualification. Preserve default execution-disabled behavior.
