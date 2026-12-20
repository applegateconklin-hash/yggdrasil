# ResidentComputeBridgeV1

Contract ID `YGG-046-05B-COMPUTE-001`, revision 1. The bridge is a Python library over `ExecutionAdapterV1`, accepts synthetic authoritative principal identity, and does not connect to the simulation action engine.

Each `dispatch(action, args, request_id)` returns a bounded JSON receipt with contract version, operation ID, request ID, action, and either result or stable error code/message. Adapter operations provide replay checks and reject request ID reuse with changed arguments. Source reads default to 24 lines and 2,400 bytes; output reads default to 2,048 bytes and cap at 4,096; observations cap project/file listings and source excerpts.

| Action group | Actions |
| --- | --- |
| Computer | `computer_open`, `computer_close`, `computer_status` |
| Projects | `project_create`, `project_list`, `project_open`, `project_close`, `project_abandon`, `project_objective`, `project_facts` |
| Files | `file_create`, `file_list`, `file_read`, `file_edit`, `file_rename`, `file_delete` |
| History | `revision_save`, `revision_compare`, `revision_restore` |
| Execution | `program_run`, `program_input`, `program_output`, `program_status`, `program_stop`, `program_suspend`, `program_resume`, `program_save` |
| Documentation | `reference_search`, `reference_read` |

`observe()` returns current project/file excerpt, available actions, capabilities, known execution status, documentation topics and explicit resident-authored project purpose, when provided. It reports stored facts only; it does not infer interest or intention. Purpose is bounded to 500 characters and is scoped to its project.

Execution starts classify interactive waits as `resident_inference`; owner player sessions classify them as `owner_interaction`. Usage receipts separately report those wait durations, active execution, startup, program suspension and total session lifetime. `program_suspend` supports both a running worker and a worker at `input()`. `program_resume` resumes the worker and restores its previous wait kind. Suspended programs retain their resident/world/host reservation and count against total session lifetime.

`project_facts` implements [ProjectStateV1](PROJECT-STATE-V1.md). It exposes source-linked records for resident-authored project facts, current files, revisions, actual execution results and diagnostics, game-authored save operations, last edits, matched successful revisions, abandonment and voluntary project resumption.

## 046-06A simulation extension

The simulation-owned bridge derives identity from its `Store` and runtime incarnation. `project_objective` creates or updates one resident-authored objective with an explicit `open`, `completed`, or `abandoned` status and operation attribution. `ProjectStateV1` stores the bounded history. `ProjectContinuityObservationV1` presents up to four open objectives only while the resident is using the computer; it does not infer or create objectives.

## Owner player interface reservation

The player contract is separate from author access and is versioned in [OwnerGamePlayerV1](OWNER-GAME-PLAYER-V1.md). `OwnerGameBridgeV1` supports listing and selecting an immutable revision, isolated player start, output, input, save, resume and end with a mock authorization provider. Each session runs from a separate project/environment; player output returns stdout and accepted prompts while author source, stderr, traceback and revision writes are excluded. It is not connected to WATCHTOWER. Player save support refers to player-local project state; arbitrary interpreter snapshots are not supported.

## Host admission contract

`HostAdmission` is a process-shared reservation ledger for future scheduler integration. Independently constructed supervisors pointed at the same private ledger serialize changes with an OS file lock. Defaults are four host programs, two per world, one per resident, and a 90-second stale heartbeat timeout. A configurable FIFO queue supports waits from zero to 30 seconds and cancellation; reservations carry installation/world/resident/runtime-incarnation ownership. Supervisors heartbeat while holding a program slot and release it when execution ends; dead supervisors lose capacity after heartbeat expiry. Stale incarnations cannot refresh or release another incarnation's reservation. `ExecutionAdapterV1.configure_admission()` connects this ledger before program starts. The app/scheduler must select and protect one shared host ledger path for all service instances. This is admission accounting, not CPU scheduling; distinct ledger paths are independent and do not share a host-wide quota.
