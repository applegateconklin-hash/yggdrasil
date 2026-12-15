# Architecture and persistence

## Runtime

The standard-library Python backend runs a decision worker independently of the HTTP server. The browser uses same-origin JSON snapshots at approximately 900 ms intervals as its live synchronization transport. It interpolates resident movement along the accepted route and issues validated visitor direction requests. Polling keeps the initial Windows launch dependency-free. A later renderer can use the same world geometry, object IDs, authoritative state and validated command interface.

The desktop and WATCHTOWER interfaces use the runtime's JSON API. Closing an interface leaves the
decision and environment workers running. For an installation that omits the UI bundle entirely,
start `python -m yggdrasil --api-only --data <world.sqlite3> --require-existing`. This mode serves
authenticated JSON and keeps the existing loopback and private-access rules. The browser launcher
and Android WebView use the standard UI-serving mode.

| Responsibility | Implementation |
| --- | --- |
| World geometry and entities | `world.py` defines places, routes, walkable geometry and stable object IDs |
| Simulation and cognition | `simulation.py` maintains the clock, observations, scheduling and owner interventions |
| Local inference | `inference.py` requests a structured action from Ollama and discards any separate thinking field |
| Action validation and execution | `actions.py` builds currently available choices and revalidates each proposal before applying it |
| Persistence | `store.py` owns transactions, identity, memories, event history, creations, recovery and snapshots |
| Knowledge | `knowledge.py` implements the offline catalog. `research.py` validates and queues reading actions through `internet_archive.py`. |
| World lifecycle | `world_manager.py` holds the registry, verifies lineage and checkpoints, and switches the single resident scheduler |
| Foundry | `making.py` owns inventory. `foundry.py` deduplicates owner deliveries and records provenance, receipts and later stock discovery. |
| Human and administrative interfaces | `server.py` serves the loopback JSON API and static browser assets |
| Presentation | `web/` renders the state in a top-down Canvas map with HTML controls and reading views |

A decision observes one point-in-time scene. It receives available action forms, source-labeled perception, recent outcomes, the current readable work, and active or saved intentions. Memory recall prioritizes a pending visitor cue, ranks terms from the current scene and intentions, and removes duplicate excerpts within each category. The bounded prompt can include one authored journal excerpt alongside relevant experiences and observations. SQLite retains the underlying history. Optional owner diagnostics record counts and decision receipts separately from cognition. See [MIMIR Behavioral Correction 001](design/MIMIR-BEHAVIORAL-CORRECTION-001.md).

Each cycle proposes one JSON action, validates it against current state, and writes the accepted outcome in one transaction. Inference runs outside that transaction, so viewing and visitor movement remain available while the model is busy. Pausing or changing configuration invalidates any response from the prior operating state. Invalid shapes and rejected actions receive only the configured number of retries. Connection failures enter a backoff of up to three minutes. Idle and rest extend the next eligible decision time. A pending conversation is offered alongside other available activities.

The main runtime uses Ollama’s structured chat and local model inventory. [Ollama chat API](https://docs.ollama.com/api/chat) and [structured outputs](https://docs.ollama.com/capabilities/structured-outputs).

## Local JSON contract

| Endpoint | Purpose |
| --- | --- |
| GET /api/ready | Loopback desktop-launch readiness, protocol, backend PID, world key and actual model |
| GET /api/world | Static geometry, locations, objects and reading catalog |
| GET /api/state | Live clock, actors, current activity, configuration and recent records |
| GET /api/events?before=ID | Page of events with their origin and structured details |
| GET /api/creations and /api/creations/ID | Creation list and individual records. Supports a visitor-access view |
| GET /api/models | Loopback Ollama status and local model inventory |
| POST /api/visitor/enter, leave, move, say, object | Owner-controlled visitor operations |
| POST /api/admin/pause, resume, step, configure, backup, restore, shutdown | Owner administrative operations |

The map coordinate space is 1156 × 800. A move activity has start and end world ticks and a path of coordinates. A completed route emits a world arrival event. A paused world holds the simulation clock. Single-step advances an unfinished activity to its end before requesting one new decision. Visitor movement remains available while paused.

## Database

The default database is `data/world.sqlite3`. SQLite runs in WAL mode with full synchronous commits and foreign keys on. Schema 11 uses `PRAGMA user_version` with an additive migration ledger. Startup requires the current supported schema, and an older database must be upgraded explicitly in staging. A missing configured world or failed integrity check stops startup.

| Record | Data |
| --- | --- |
| `world` | World tick, settings, current activity, resident position, profile, visitor and relationship state |
| `events` | Ordered outcomes, timestamps, actor origin, summaries and structured details |
| `memories` | Observed experiences, discoveries, conversations and authored interpretations linked to events |
| `artifacts` | Documents, journals and described objects with stable IDs, ownership by the single resident, folder and sharing state |
| `messages` | Both speakers’ messages, pending state and reply linkage |
| `decisions` | Unique IDs for successfully committed model decisions |

The backend checkpoints the clock during operation and persists every committed action or intervention. On restart the visitor begins outside the world. Identity, position, unfinished activity and pending messages are recovered from SQLite. Time starts from the saved tick with no catch-up. An abrupt exit can lose up to the last unsaved clock checkpoint and any uncommitted decision. A graceful shutdown closes generation, persists the current world and releases the database and endpoint leases.

The [World Manager](world-manager.md) keeps a private selection registry beside the base deployment. Named checkpoints use SQLite backup, hash and lineage verification, and a verified pre-restore copy. A cutover drains the previous scheduler, verifies the candidate and only then releases the replacement scheduler. Managed world directories and all external backup copies should remain private.


## MIMIR resident perception

The V1 perception layer derives the scene from the resident's current route position. It describes local objects and materials, nearby plants, wildlife actions and simulated environmental cues. Indoor rooms limit exposure to objects and actors outside their boundaries. Explicit conversations carry speaker and provenance. The resident can inspect nearby habitat through a validated action. Weather and time observations will share the environment provider in M07.

Every memory retains its original event link. Schema 5 adds a bounded term index with a maximum of 40 candidates per query term plus 128 recent records. Older distinctive memories can surface through relevant terms. Up to eight source-linked excerpts enter a decision, with pending conversation terms weighted above ambient topics. This lexical retrieval uses bounded candidates rather than exhaustive semantic similarity. Unseen visitor arrivals and unrelated world events stay outside the decision input. Evidence for authored profile changes must refer to known experience.

Authoring a new self-description, name, goal, preference, interest, relationship or project appends a complete profile version. The migration recovers earlier versions when the Genesis decision and its linked authored text unambiguously identify the version. Original records remain available. No model reasoning trace is stored. The deterministic tests exercise permissions and persistence independently of what a model might spontaneously choose.


## Personal Archive contract

`POST /api/session` opens a local mode and returns a short-lived bearer token used by the local client. Static assets and desktop readiness are available before the token. `GET /api/archive/{section}` lists writings, memories, profile versions or life history. It accepts `q`, `category`, `from`, `to` and numeric `before` cursors. `GET /api/archive/{section}/{id}` returns the complete selected record to the owner. New persistent drafts will appear in the writings section once the creation milestone implements them.
