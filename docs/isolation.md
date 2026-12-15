# Local isolation

The inhabitant acts through an allowlist. It proposes one JSON action and the simulation checks the choice, target, current location, visitor presence, required fields, types and length limits before execution. Resource IDs are looked up within application records. Model-authored strings are stored as text in SQLite and displayed as text nodes in the browser.

The browser server binds to 127.0.0.1 and validates the HTTP Host. Mutations require the application origin and JSON. A restrictive Content Security Policy blocks framing, foreign scripts and resource fetches through this UI. The operating modes are owner views on one local application. This release relies on local OS account trust for people and processes with loopback access. Every same-origin local owner has administrator access.

The Ollama client connects directly to 127.0.0.1, refuses unregistered and cloud-tagged model names and checks for local manifest data before sending observations. The local inference client uses no HTTP proxy or external fallback. It checks that the model is already installed and offers no downloads. The V1 backend holds both deployment and local-account endpoint leases to prevent a parallel YGGDRASIL worker on the same endpoint. Other applications can still use the running Ollama service independently.

The resident has no shell, host path, arbitrary URL, credential, account or application configuration capability. A configured owner may enable the bounded [Internet Archive reader](internet-archive.md), which accepts vetted public search keys, verifies rights and HTTPS destinations and treats retrieved text as data. The owner-facing launch and qualification scripts are outside the resident action interface. The application accesses only its known page assets and the owner’s chosen database and snapshot paths. Application data, including journals and messages, remains readable to the OS account that owns those files.

Only the final decision payload is parsed, with server-side validation and transaction rollback on rejection. Separate model reasoning returned by Ollama is discarded. Decision events contain the observable action, relevant references and numeric inference metrics. Journals are authored text. This experimental simulation does not establish subjective experience.

## Release limits

One resident and one fixed owner identity are supported. Atlas layout and terminal tools are local, and crafted objects are persistent records rather than movable physics bodies. Memory ranking uses a bounded recent window. The interface offers no filtering or browsing of the full internal memory record. Backups live alongside the local world unless manually copied. Behavior varies with model and context. Qualifying a bounded run provides release evidence within that run’s observed conditions.


## V1 local roles and Personal Archive

The V1 loopback application validates requests to open a local session. The desktop browser keeps its active mode token in memory for each tab. The server enforces Observer, Visitor and Administrator privileges through exact-origin JSON requests and mode-bound tokens with expiry and rotation. The local bootstrap boundary trusts the logged-in operating-system user and local processes. Keep the desktop port on loopback. WATCHTOWER uses a separate loopback proxy listener, a paired-device grant and origin/CSRF checks. Its optional Foundry grant permits server-validated material deliveries into the selected world. Lifecycle operations, device approval and other sensitive Administrator commands remain on the local listener.

The Observer can search and open full authored entries and linked history through read-only, query-only SQLite connections. Access uses search parameters, date filters and bounded cursor pages. It produces no changes to the simulation, including the visitor avatar. Visitor mode sees only explicitly shared artifacts, simple movement and activity information and the visitor conversation. Server projections remove private titles, bodies, history, settings and ownership data. Administrator interventions retain a separate mode and event origin. Session identifiers are not written to the world.
