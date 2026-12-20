# Ginnungagap world and resident-compute integration contract

Contract ID `YGG-046-06A-GINNUNGAGAP-001`, version 1. This interface is implemented by the independent 06A candidate. It does not activate resident computing in production or alter WATCHTOWER, Android, shared owner administration, global resource governance or Test Lab presentation.

## World definition

`WorldDefinitionV1` resolves persisted metadata into a type, preset, seed, place graph, object graph, environment descriptor and capability set. Supported type IDs are `MIDGARD` and `GINNUNGAGAP`; Ginnungagap accepts `VOID` or `FRONTIER`. Missing metadata resolves to `MIDGARD/DEFAULT`. A definition is deterministic for a given version, type, preset and seed. The existing 100-book `LocalArchive` remains shared by identity and content; no retired starter books are introduced.

World Manager create requests may pass:

```json
{
  "world_definition": {
    "version": 1,
    "world_type": "GINNUNGAGAP",
    "environment_preset": "FRONTIER",
    "seed": 460605,
    "configuration": {}
  }
}
```

The versioned configuration contract validates programming, execution, documentation, general library, correspondence, welcome letter, journal, storage and creative permissions. Execution requires both an explicitly disposable laboratory configuration and a verified runtime. World mutation is rejected. Existing worlds without a definition remain Midgard.

## Resident computer boundary

`GinnungagapComputerGatewayV1` is owned by the simulation and uses `ExecutionAdapterV1`, `ResidentComputeBridgeV1` and `ProjectStateV1`. It derives installation, world and resident identity from the simulation and Store and binds the adapter to the current runtime incarnation. The adapter rejects a prior-incarnation request with `stale_runtime`; only the stable environment-creation receipt is intentionally unbound. Resident actions carry only an adapter operation and its arguments; request IDs derive from the committed decision ID. The virtual root is under that world’s private storage directory.

A Python run requires `computing_enabled`, `laboratory_mode`, an injected runtime, and successful runtime asset validation. Each Ginnungagap adapter receives a private runtime instance over the validated shared asset paths so persisted per-world memory, fuel, storage, file, output and concurrency limits apply to the actual guest host. A missing runtime returns `sandbox_unavailable`; no host Python fallback is present. An optional injected `HostAdmission` ledger applies cross-instance host, world and resident quotas. This candidate does not connect the ledger to production-wide resource governance.

The bridge returns bounded facts and source-linked project history. Residents can explicitly record or update project objectives with `project_objective`; open, completed and abandoned statuses remain resident-authored records. When the resident is using the computer, `ProjectContinuityObservationV1` adds a compact, factual projection to the model observation: active project and resident-authored purpose, up to four open objectives, last edited file, current and last successful revision, two recent execution outcomes, a separately retained latest error excerpt, pending `input()` prompt, two recent game saves, two prior revisions, and three recent project statuses including voluntary abandonment. Project names, purposes and objectives are explicitly resident-authored metadata; no objective is inferred or created. Each text excerpt is bounded, and the complete observation remains subject to the configured observation-byte ceiling. The full source-linked `ProjectStateV1` remains available through explicit computer inspection. Future world operations require a separate restricted broker and simulation-side validation.

## Owner game player boundary

`GinnungagapOwnerGameGatewayV1` provides a separate synthetic owner-play seam over the accepted `OwnerGamePlayerV1` contract. `PersistentMockGameSharing` preserves world-scoped mock publication through a service restart. `MockPlayerAuthorization` must be explicitly enabled by a qualification fixture; the default denies owner starts. Each player session copies an immutable resident revision to a different disposable environment and keeps player save files and resource accounting separate from the author. It is not an owner-authenticated HTTP endpoint and is not connected to WATCHTOWER.

## Persistence and recovery

Schema 18 adds versioned world-definition metadata while retaining existing Midgard rows. New-world type, preset, seed and capability configuration survive restart and checkpoint/restore. Each computing environment has a deterministic per-world identity and durable project database; bridge project selection and request receipts recover across service restart. A snapshot publication failure is reported as `snapshot_failure`; savepoint rollback preserves the last valid project files.

## World presentation

`Simulation.static_world()` returns the versioned definition, places, paths, objects, catalog and region descriptor. Resident observations add world-specific location and environment, computer capabilities, bounded project/file state, execution state and last operation receipt. A lightweight isolated viewer is delivered with the qualification evidence. No application-wide UI redesign is included.

## Compatibility and unresolved integration

Existing Midgard data, geometry, action set, cognition, research and ordinary correspondence remain on the default definition. Ginnungagap does not offer Midgard garden, workshop, companion or settlement actions. Owner correspondence and welcome-letter policy remain independently configured.

The owner configuration contract is implemented as validated World Manager input and persisted metadata; Codex A’s active administration work is not modified. Production runtime injection, authenticated owner access, phone presentation, MIMIR consumer wiring, independent containment audit and production activation remain separate gates.
