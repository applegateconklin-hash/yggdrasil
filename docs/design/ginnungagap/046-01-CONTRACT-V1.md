# WATCHTOWER compatibility contracts — version 1

Specification ID `YGG-046-CONTRACT-001`, revision 1. This describes the integrated current interfaces; it does not activate the later universal-management architecture. Additional fields are additive. Unsupported operations remain refused; clients must not infer authority from a visible link.

## Identity and selection

| Field | Meaning and boundary |
|---|---|
| `world_id` / controller `world` | Stable 32-character lowercase hexadecimal world identity. Never a filesystem path supplied by the phone. Resolved through the existing World Manager registry. |
| `world_runtime` / controller `instance` / local mutation `revision` | Ephemeral running simulation identity. Changes on restart/switch. Required for lifecycle mutation; never substitute the stable world ID. Stopped controller state has null instance. |
| `resident_id` | Existing store-owned resident namespace. Keep independent from the human-visible name and from phone device identity. |
| Event ID | Database-local integer; exports/aggregation must retain its world scope. It is not globally unique. |
| Controller lineage | Configured deployment root identity in its own DeviceAccess store. May control the selected descendant world; does not enumerate arbitrary host roots. |

`GET /api/ready` retains desktop protocol 2, schema version and path fingerprint; adds `world_runtime`. `GET /api/state` adds stable `world_id` alongside existing `world_runtime`. Authorization for each endpoint is unchanged. Empty-world local readiness is supported, but independent phone lifecycle bootstrap is not.

Future installation IDs and restore lineage epochs require an additive migration and separate approval. They are not fabricated from current world IDs in this version.

## Lifecycle and durable operation receipts

Independent mount `/world-controls/`, served by a separate loopback helper behind the approved private HTTPS origin. `GET /api/state` within this mount reports paired state and, for a control grantee, `{world, status, instance, csrf}`. Status is `stopped`, `starting` or `running`; it describes backend availability, not autonomy pause.

`POST /api/start` and `/api/stop` accept exactly `{world, instance, request_id}`. `/api/fresh` additionally requires `{name, confirm:true}`. `request_id` is UUID v4. JSON content type, exact Host/Origin, control session and CSRF remain mandatory. Simultaneous lifecycle mutation returns 409. Stale world/instance returns 409 before any effect. Unknown action/fields reject. `fresh` is explicitly create/select/start, not reset-in-place.

Before effect, persist the `(device, request_id, payload fingerprint)` receipt. On completion, persist the resulting state. Repeating the same request returns the saved result with `replayed:true`; a changed payload with that ID returns 409. A lost response is not permission to manufacture a new request ID and repeat the effect.

`GET /api/requests/<request_id>` is device-scoped:

- `unknown`: no receipt for this device. Not proof that some other device did nothing.
- `unconfirmed`: execution was begun but no completed result is durable. Replays refuse. Inspect state and reconcile; no automatic repeat.
- `completed`: durable result available, including if the client disconnected before receiving it.

The receipt store and operator credential are separate from resident data. Service shutdown refuses while an operation holds the helper's lock. Ordinary UI close does not stop the helper or resident.

## Grants and sessions

Ordinary WATCHTOWER retains observer/visitor/mail/foundry/lab roles. Its default pairing role set **excludes** `world_control`, `admin` and future owner roles. Baseline observation after pairing is not full archive permission. Local Administrator restrictions, Origin/session checks and Test Lab owner restrictions remain intact.

The control helper has a separate role namespace `{world_control}`, device store, pairing ceremony and `__Host-yggdrasil-world-control` cookie. Ordinary WATCHTOWER's cookie cannot authorize it. Control grant does not authorize archive, mail, Test Lab, arbitrary world selection or owner configuration APIs.

Default ordinary sessions retain 30-minute idle / 12-hour absolute expiry. Controller sessions retain the donor's 7-day idle / 30-day absolute expiry. Both use expiring, single-use pairing and revocation, exact private origin, secure HttpOnly cookies and CSRF. No new key format, signature mechanism or cryptographic algorithm is introduced.

## Runtime ownership and Test Lab

One active resident selection per current World Manager; one resident decision at a time. Project/account Ollama endpoint leases remain exclusive. A source integration must not remove this protection to simulate concurrency.

Standalone Test Lab retains API version 3, its own root and run leases, validated disposable fixtures, deadlines and existing GPU checks. The new Administrator link only navigates; it neither loads a model nor changes a world. Embedded lab APIs retain their previous grant scope. Mock tests must select mock execution explicitly.

Future multi-runtime scheduling and shared inference arbitration belong to Phase 03, with distinct runtime IDs, cancellation ownership and world-bound receipts. No such concurrent execution is claimed here.

## Android client compatibility

Retain `com.brokkr.watchtower`, API 26 minimum / 35 target, same-origin configured `.ts.net` HTTPS and ordinary Android TLS verification. No host address or credential is compiled into the client. JavaScript message bridge remains origin-bound and narrowly typed; exports remain the permitted CSV/JSONL files with a 16 MiB bound and scoped provider sharing.

Navigation prefers the integrated activity-feed controls and falls back to the previous host tab structure. A disabled History control reports the required Observer grant; it never grants that role. Missing server capabilities are unavailable, not fabricated.

Release signing and version promotion remain future release work. `-CompileOnly` verifies resources, Java and DEX with no key; its unsigned output cannot serve as an owner upgrade.
