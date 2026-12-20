# ExecutionAdapterV1 — independent resident computing contract

Contract ID `YGG-046-05A-EXEC-001`, revision 1. This subsystem is an independent library. It does not call the application simulation, inference provider, World Manager, WATCHTOWER, or production database.

## Identity and authority

Every environment-bound action supplies `installation_id`, `world_id`, `resident_id`, `environment_id`, the currently bound `runtime_incarnation`, and a unique `request_id`. The adapter verifies these against its environment and active service binding. Rebinding after service restart makes requests from the prior incarnation fail with `stale_runtime`. Project, revision, execution, operation, and runtime incarnation IDs are returned when relevant. A caller must derive these identities from its authoritative integration layer; the prototype accepts synthetic identities for qualification. IDs never encode host paths. Reusing a request ID with different arguments is rejected. Retrying identical arguments returns the stored operation receipt.

The bootstrap `create_environment` call supplies installation/world/resident IDs and a request ID; it returns the new environment ID through `creation_receipt`. This stable creation receipt is intentionally not bound to a runtime incarnation and cannot authorize later operations. Reusing that request after closing and reopening returns the same environment and a replayed receipt. `open_environment`, `close_environment`, and disposable destruction accept optional attributed request IDs; these are privileged lifecycle calls rather than resident program actions. Destruction deletes its own receipt with the disposable database.

The future integration layer must authenticate callers, authorize resident and owner operations, and serialize resident decisions. The adapter does not expose an HTTP server. Its file and execution methods never grant world mutation. `yggworld` is reserved for a future simulation-validated broker and is absent in version 1.

## Operations

`create_environment`, `capabilities`, `close_environment`, `destroy_disposable_environment`; `create_project`, `list_projects`, `open_project`, `mark_project_abandoned`, `create_directory`, `list_files`, `read_file`, `write_file`, `edit_file`, `rename_file`, `delete_file`, `export_file`, `import_file`; `save_revision`, `list_revisions`, `compare_revisions`, `restore_revision`; `execute`, `supply_input`, `read_output`, `inspect_execution`, `suspend_program`, `resume_suspended_program`, `interrupt`, `terminate`, `resource_usage`; `save_program_state`, `resume_program_state`; `list_reference_topics`, `search_reference`, `get_reference`, `bookmark_reference`, `list_bookmarks`.

All results include `contract_version: 1`, identity, `operation_id`, and request attribution. Errors use stable codes and bounded details. File reads support line ranges and a byte cap. Edits use expected content hashes and explicit line replacement. Output uses sequence cursors. Results and histories have configurable size bounds. Game-authored save files persist; arbitrary interpreter memory snapshots are not promised.

## Execution boundary

The selected candidate is CPython 3.13 WASI hosted by the subsystem's embedded Wasmtime 46.0.3 quota host. Each guest receives a custom in-memory virtual filesystem with read-only standard library files and one writable project tree. Guest writes are checked atomically against file, byte, file-count and directory-count quotas. It receives no host directory, inherited credential variables, socket or HTTP capability. Wasmtime memory and fuel, the Windows Job Object process-memory bound, and supervisor output/session limits apply. Closed project files are atomically snapshotted for recovery; one extra project-sized private snapshot may temporarily exist on host storage. A missing or invalid runtime fails closed as `sandbox_unavailable`.

Project files and revisions are stored in a per-environment SQLite database under a caller-selected **synthetic** root. Operations use transactions and content hashes. Execution stages files in a fresh private directory, then imports regular files after quota and path checks. The integration layer must choose a private root outside existing worlds and arrange preservation/backup before any future activation.

## Result states

Execution states are `starting`, `running`, `waiting_for_input`, `suspended`, `completed`, `runtime_error`, `execution_timeout`, `memory_limit`, `output_limit`, `storage_limit`, `user_cancelled`, `resident_cancelled`, `sandbox_unavailable`, and `service_interruption`. Active, interpreter startup, resident inference, owner interaction, explicit suspension and total session time are accounted separately. Explicit suspension can pause a running native worker, or change a worker already blocked in `input()` to a suspended state. Resume restores its previous wait kind. Process-suspended time still counts toward total session lifetime. `waiting_for_input` is reported for supported Python `input()` calls; direct low-level stdin reads may appear as `running` and remain subject to active/fuel limits.

## Integration question

The future application integration owner must decide how its authenticated resident actions and owner/player grants map to this adapter's synthetic identity context, and how project database backup follows world lineage. This branch does not edit shared application entry points.
