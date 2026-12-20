# ProjectStateV1

Contract ID `YGG-046-05B-STATE-001`, revision 1. `ProjectStateV1.read(ctx, project_id)` returns bounded factual records backed by the authoritative synthetic environment database and, when provided, its `ResidentComputeBridgeV1` state database.

The response includes project creation time and resident-authored name, explicit resident-authored purpose with its bridge scope, source file paths and hashes, revision IDs and hashes, execution attempts with source project hash and genuine interpreter diagnostics, the last edited file, the most recent successful execution, any matching saved revision, game-authored save records, and project lifecycle events. Every derived file, execution, revision, save, or lifecycle fact identifies its source record or operation receipt. Error excerpts are bounded to 1,200 characters and histories are capped.

`project_abandon` records an explicit abandonment decision. `project_open` records a voluntary resumption with the source project hash and caller/runtime attribution. `project_close` means that the programming workspace was closed; it does not imply abandonment. No status, interest, or intention is inferred when the resident has not recorded one.

`last_successful_execution` identifies the exact project hash used at launch. `matching_revision_id` is present only when a saved revision has that same hash. Game save records refer to game-authored files and the revision receipt created by `save_program_state`; they are not interpreter snapshots.

The contract is read-only except for the explicit `abandon` operation. It contains no world-mutation capability. The prototype stores purpose in the bridge state database and all other evidence in the environment database; an eventual MIMIR integration must preserve both stores and their lineage.
