# ResidentComputeBridgeV1

Contract ID `YGG-046-05B-COMPUTE-001`, revision 1. The bridge is a Python library over `ExecutionAdapterV1`, accepts synthetic authoritative principal identity, and does not connect to the simulation action engine.

Each `dispatch(action, args, request_id)` returns a bounded JSON receipt with contract version, operation ID, request ID, action, and either result or stable error code/message. Adapter operations provide replay checks and reject request ID reuse with changed arguments. Source reads default to 24 lines and 2,400 bytes; output reads default to 2,048 bytes and cap at 4,096; observations cap project/file listings and source excerpts.

| Action group | Actions |
| --- | --- |
| Computer | `computer_open`, `computer_close`, `computer_status` |
| Projects | `project_create`, `project_list`, `project_open`, `project_close` |
| Files | `file_create`, `file_list`, `file_read`, `file_edit`, `file_rename`, `file_delete` |
| History | `revision_save`, `revision_compare`, `revision_restore` |
| Execution | `program_run`, `program_input`, `program_output`, `program_status`, `program_stop`, `program_save` |
| Documentation | `reference_search`, `reference_read` |

`observe()` returns current project/file excerpt, available actions, capabilities, known execution status, documentation topics and explicit resident-authored project purpose, when provided. It reports stored facts only; it does not infer interest or intention. Purpose is bounded to 500 characters and is scoped to its project.

## Owner player interface reservation

The player contract is separate from author access. `OwnerGameBridgeV1` supports listing and selecting an immutable revision, isolated player start, output, input, save, resume and end with a mock authorization provider. Each session runs from a separate project/environment; player output returns stdout and accepted prompts while author source, stderr, traceback and revision writes are excluded. It is not connected to WATCHTOWER. Player save support refers to player-local project state; arbitrary interpreter snapshots are not supported.

## Host admission contract

`HostAdmission` is a process-shared reservation ledger for future scheduler integration. Independently constructed supervisors pointed at the same private ledger serialize changes with an OS file lock. Defaults are four host programs, two per world, one per resident, and a 90-second stale heartbeat timeout. Each reservation carries installation/world/resident/runtime-incarnation ownership. Supervisors heartbeat while holding a program slot and release it when execution ends; dead supervisors lose capacity after heartbeat expiry. Stale incarnations cannot refresh or release another incarnation's reservation. `ExecutionAdapterV1.configure_admission()` connects this ledger before program starts. The app/scheduler must choose and protect one host ledger path and run a heartbeat service for long sessions. This is admission accounting, not CPU scheduling or a hard host-wide quota if different ledger paths are configured.
