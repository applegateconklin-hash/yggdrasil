# YGG-046-06A qualification and delivery status

## Source and boundary

Branch: `codex/ygg-046-06a-ginnungagap-foundation` (commit is recorded after final qualification). Verified parent: 046-03 commit `a179d20f278f69a63c94c9e795197727c1baf883`; exact 046-05B donor `b6bf067f39feb0e317487e3b34385047c3e17caf`; merge base `639383b59543a0e009dcd7c1fe227d9757cb7358`. See [source map](SOURCE-MAP-046-06A.md) and [versioned integration contract](INTEGRATION-CONTRACT-V1.md).

All qualification data uses disposable synthetic worlds/residents. No owner world, Vesper, Birch Crossing, GPU, real inference, production activation or system security change was used. The embedded WASI runtime assets were acquired and built locally using the pinned project bootstrap and are ignored by Git.

## Implementation evidence

- World Manager persists selectable `MIDGARD/DEFAULT`, `GINNUNGAGAP/VOID` and `GINNUNGAGAP/FRONTIER` definitions, configuration, seed and capabilities. Fresh-world flow preserves the selected Ginnungagap type and preset.
- World type drives place graph, objects, movement, local perception, offered actions and static world presentation. Ginnungagap does not inherit Midgard workshop, garden, companion or settlement actions.
- `GinnungagapComputerGatewayV1` uses Store-derived identity and a deterministic per-world adapter environment. Runtime incarnation changes across service restart and stays part of program operation attribution. No model request accepts identity/root/capability fields.
- Resident program creation, edits, run/input/output, errors, revisions and project facts use `ResidentComputeBridgeV1`; full source-linked `ProjectStateV1` facts appear on explicit computer inspection. Residents can record, complete and abandon explicit project objectives. Computing observations also include a compact `ProjectContinuityObservationV1` projection with active project, authored purpose/objectives, source and revision facts, recent results, retained error, pending input, saves and abandoned project status.
- Python execution requires explicit disposable lab mode plus the injected digest-verified CPython-WASI/embedded Wasmtime runtime. Missing runtime returns `sandbox_unavailable`. No host Python fallback exists.
- Optional shared `HostAdmission` injection applies host, world and resident admission quotas. Three synthetic worlds were run concurrently through the accepted 046-03 runtime architecture using mock inference: Midgard remained the selected primary runtime, while Void and Frontier ran in separately identified OS worker processes. Both Ginnungagap workers constructed their own digest-verified CPython-WASI runtime from explicitly supplied laboratory asset paths and connected to a process-shared SQLite admission ledger. Identically named projects had distinct ownership. A genuine World B runtime failure did not disturb its other waiting program or World C; restarting World C left World B's waiting program intact. Admission reservations were independently observed and released on terminal/restart paths.
- Mock owner publication survives service restart in a per-world publication ledger. The selected immutable revision starts in a separate disposable environment with separate owner input/output/save. Resident source hash and `save-resident.json` remained unchanged after owner play. Authorization is the explicit mock test provider only.
- Guest snapshot publication now uses a SQLite savepoint. Injected synthetic disk-full during publication reports `snapshot_failure`, preserves the previous file hash and passes SQLite integrity check. Actual host-volume exhaustion remains untested.

## Genuine end-to-end run

Command: `python -m tools.ginnungagap.demo evidence/046-06a/end-to-end.json`.

The result is preserved in [end-to-end evidence](../../../evidence/046-06a/end-to-end.json), with a companion [offline world and computer debug viewer](../../../evidence/046-06a/end-to-end.html). The synthetic resident wrote and debugged actual Python under CPython 3.13.15 WASI, played an original text game through invalid input and multiple turns, saved game state, left the computer, completed 100 unrelated simulation actions, returned, recovered project/revision/save after service restart, resumed progress, edited source incrementally and saved a second revision. The mock owner then played the selected revision using a separate player environment and save.

The latest report records approximate cold interpreter startup and first-input response, service recovery and serialized observation bytes. The latest run measured 2.5 s cold interpreter startup, 0.0078 s first interactive response and 0.1077 s service recovery. The initial serialized observation measured 6,185 UTF-8 bytes; the bounded project continuity observation after 100 unrelated decisions measured 7,182 bytes against the 7,296-byte configured limit. Tokenizer size was not measured. It is laboratory evidence only.

## Test results

- Focused Ginnungagap integration: **8 tests passed** in 30.198 s, including notebook read/write, bounded resident project continuity, attributed objective create/update, completed-objective filtering and objective recovery after restart, responsive viewer structure, per-world runtime resource enforcement, three concurrent synthetic worlds, cross-world admission, stale incarnation refusal after Frontier restart and independent failure. The run log is [ginnungagap-regression.log](../../../evidence/046-06a/ginnungagap-regression.log).
- Accepted process-worker/Ginnungagap regression: **15 tests passed** in 61.760 s, including three simultaneous Midgard/Void/Frontier runtimes, mock inference in each runtime, genuine process-hosted WASI programs, shared admission, isolated runtime failure and independent Frontier restart. The run log is [process-world-compute-regression.log](../../../evidence/046-06a/process-world-compute-regression.log).
- Resident computing regression: **55 tests passed** in 113.474 s (`python -m unittest discover -s tests/resident_compute -v`), including genuine WASI execution, resource boundary, recovery, owner bridge, cross-instance admission, stale runtime refusal and interrupted import rollback. The run log is [resident-compute-regression.log](../../../evidence/046-06a/resident-compute-regression.log).
- Embedded Rust quota VFS: **4 tests passed**, 0 failed (`cargo test --locked --release`; 1m57s build, 0.02s tests).
- Full application CPU regression: **330 passed, 2 skipped (332 total), 230.992 s**, `python -m unittest discover -s tests -v`; output preserved in [full-cpu-final.log](../../../evidence/046-06a/full-cpu-final.log). The two skips are Windows symlink capability skips. Historical migration rollback fixtures now remove v18 state, with all three corrected tests passing. The existing MIMIR deadline fixture now leaves one second for setup and crosses the cutoff only in its 1.2-second delayed commit; its corrected isolated run passed. The preceding full-suite failure remains in [full-cpu-deadline-failure.log](../../../evidence/046-06a/full-cpu-deadline-failure.log), with correction evidence in [deadline-fixture-correction.md](../../../evidence/046-06a/deadline-fixture-correction.md).
- A user-supplied browser screenshot exposed horizontal overflow and a squeezed world-map card in the initial viewer layout. The viewer now uses shrinkable grid tracks, wraps long capability text and retains a single-column narrow layout. Static validation checks those constraints; the result is [viewer-static-validation.json](../../../evidence/046-06a/viewer-static-validation.json). The refreshed user-rendered screenshot at [ginnungagap-viewer-user-rendered.png](../../../evidence/046-06a/ginnungagap-viewer-user-rendered.png) confirms the narrow viewport fits without horizontal overflow and long capability text wraps inside its card.

The inherited 046-05B integrated CPU transcript preserves its raw `Ran 313 tests, 2 skipped` text. The corrected account is **311 passed, 2 skipped (313 total)**. The original log remains unchanged.

## Separate dispositions

| Area | 06A disposition |
| --- | --- |
| World type and preset configuration | Pass for V1 backend contract, persistence, selection and synthetic tests. A new authenticated owner administration UI is not included. |
| Adapter functionality | Pass for existing 05A/05B suite plus simulation-owned action adapter, source-linked objective records and bounded `ProjectContinuityObservationV1` projection. |
| Genuine Python execution | Pass for digest-verified CPython 3.13.15 WASI with embedded Wasmtime 46.0.3 in explicitly enabled disposable lab fixtures. |
| Interactive programs and game | Pass for genuine end-to-end resident and separate mock-owner input/output, save and reload. |
| Persistence and revisions | Pass for tested source, game save, revision, bridge selection, service restart and mock publication continuity. |
| Resource enforcement | Pass for inherited guest/host/output/storage limits, effective per-world runtime limits, shared injected admission and synthetic snapshot publication failure preservation. Actual disk-full and host-wide production admission are not verified. |
| Isolation qualification | Partial. Runtime controls and disposable probes are evidence; independent containment audit and broad adversarial review are outstanding. Controlled tests cover interrupted file writes, interrupted import transaction rollback, synthetic disk-full snapshot publication, stale service incarnation, supervisor interruption/recovery and worker admission cleanup. |
| Multi-world separation | Pass for the synthetic 046-03 process-worker fixture: distinct Midgard/Void/Frontier runtime identities, projects, OS worker PIDs for secondary worlds, mock inference, shared admission, process-hosted Python failure and restart isolation. It does not qualify host-wide production admission or cross-installation limits. |
| Presentation | Pass for the isolated static viewer and narrow-width rendering. A user screenshot verified the corrected layout without horizontal overflow. This does not qualify application-wide visual integration. |
| Application integration | Partial; backend integration only. Authenticated owner UI/phone integration and Codex A’s active UI work are excluded. |
| Production readiness | Not accepted. No activation. |

## Remaining integration work

Recommended 046-06B scope: independent containment audit and actual bounded host-volume failure testing; integrate the V1 definition and computer summary into the future owner administration/presentation surface without modifying Codex A’s live work; add an authenticated owner identity provider and end-to-end browser qualification; define service-owned runtime-asset and admission-ledger lifecycle for any approved laboratory worker deployment. Preserve default execution-disabled behavior.
