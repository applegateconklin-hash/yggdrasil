# OwnerGamePlayerV1

Contract ID `YGG-046-05B-PLAYER-001`, revision 1. `OwnerGameBridgeV1` exposes an explicit mock publication and mock-authorized player interface over immutable resident revisions. It is independent of WATCHTOWER routes and Android code. Only revisions published to the synthetic world-scoped `MockGameSharing` registry appear in `shared_games` or may start an owner session.

| Operation | Behavior |
| --- | --- |
| `publish(identity, project_id, revision_id)` | Verifies source identity and revision, then publishes that exact immutable revision to the mock world-scoped game registry. |
| `shared_games(identity)` | Lists bounded playable project/revision pairs available to the supplied synthetic world context. |
| `start(identity, project_id, revision_id, owner_id)` | Checks the mock authorization provider and copies that revision into a fresh, owner-attributed disposable environment. |
| `run(session_id, entry)` | Starts an independent Python session classified as waiting for owner interaction. |
| `output(session_id, execution_id, cursor, budget)` | Returns bounded stdout events and sequence pagination. Tracebacks, stderr and author operations remain private. |
| `input(session_id, execution_id, text)` | Supplies attributed player input to the selected session. |
| `save(session_id, execution_id, path)` | After game completion, saves a game-authored file as a player-local revision. |
| `resume(session_id, entry, state_path)` | Starts a new interpreter that reads the selected player-local game save. |
| `end(session_id)` | Terminates and destroys only the disposable player environment. |

Player sessions have separate project trees, source copies, save files, execution IDs, and resource accounting. They cannot write to the resident's project database or revisions. Save files are application-authored data; arbitrary Python interpreter snapshots are unsupported. The mock authorization provider is a contract fixture, not owner authentication suitable for deployment.
