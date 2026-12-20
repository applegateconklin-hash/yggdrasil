# Ginnungagap world and resident-compute integration contract

Contract ID `YGG-046-06A-GINNUNGAGAP-001`, version 1. This contract defines the early interface boundary for the 06A candidate. It does not activate resident computing or alter WATCHTOWER, Android, global resource governance or Test Lab presentation.

## World definition

`WorldDefinitionV1` resolves authoritative persisted metadata into a type, preset, seed, place graph, object graph, environment provider, documentation scope, welcome content and capability set. Supported type IDs are `MIDGARD` and `GINNUNGAGAP`; the latter accepts `VOID` or `FRONTIER`. Missing type metadata resolves to `MIDGARD/DEFAULT`. A definition is deterministic for a given version, type, preset and seed. Preset choice changes the exterior environment only; resident profile, cognition, letter, library and computing policy are held constant in matched fixtures.

The simulation owns the resolved definition. A model action can select a currently offered capability but cannot supply world ID, resident ID, installation ID, runtime incarnation, filesystem root or permission grants.

## Resident computer boundary

`GinnungagapComputerGatewayV1` is simulation-owned and wraps `ExecutionAdapterV1`, `ResidentComputeBridgeV1`, `ProjectStateV1` and the 05B owner-game contract. It obtains installation/world/resident/runtime identity from the current simulation and Store, creates bounded request IDs from committed decision identity, and emits factual receipts. Resident actions contain only operation arguments. A `DISPOSABLE_LAB` configuration and injected qualified runtime are both required to permit execution; ordinary and permanent world configurations default to disabled. Missing runtime fails closed.

Resident observation retrieval is bounded and source-linked. Project facts, pending prompts, errors and console excerpts are supplied only for the active Ginnungagap resident and never as inferred interests. The gateway does not implement world mutation. A future `yggworld` provider must validate each call in the simulation engine.

## Persistence and recovery

Schema 18 adds versioned world-definition metadata while retaining existing Midgard rows and behavior. New-world identity, type, preset, seed and capability configuration survive restart and checkpoint/restore. The resident-computer environment uses an isolated per-world root and its own durable store. The owner player path is separate from the author environment. Creation and integration events reference operation IDs and bounded receipts; source text and arbitrary host paths are not placed in simulation events.

## Library, correspondence and research

All definitions use the existing verified `LocalArchive` (100-book identity and content) and existing `Research` abstraction. The retired starter titles stay excluded. Research fixtures are offline. Resident software receives no network capability. Existing mail policy and startup welcome-letter provenance remain authoritative; each Ginnungagap definition stores its versioned letter text/hash and sends it at most once on awakening.

## Ownership and compatibility

Shared engine seams are limited to additive migration, Store creation metadata, World Manager creation/configuration, dynamic simulation definition injection, action/perception/static-world presentation, and new versioned Ginnungagap modules. Existing Midgard data with no definition row remains `MIDGARD/DEFAULT`; its existing region ID, geometry, action set, cognition, library, correspondence and computing-disabled behavior are preserved. No 046-04 source is merged.

## Initial questions for subsequent integration

1. The integration owner must decide how a later authenticated owner configuration UI sets `DISPOSABLE_LAB`; this candidate exposes only a validated backend contract and test fixture.
2. A future MIMIR integration may consume bounded `ProjectStateV1` records through the gateway; this candidate does not turn project activity into inferred goals.
3. A future WATCHTOWER view may render the returned versioned map and creation summary; this candidate does not change WATCHTOWER routes.
