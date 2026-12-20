# YGG-046-03 concurrent-world runtime contract

Parent source: `639383b59543a0e009dcd7c1fe227d9757cb7358` on `codex/ygg-046-02-watchtower-management`.
Implementation branch: `codex/ygg-046-03-concurrent-worlds`.

## Implemented runtime contract

- World identity remains the World Manager's immutable 32-character ID. Each runtime also carries the installation ID, resident ID, and a fresh runtime-incarnation UUID.
- `ProcessWorldWorkers` uses the existing World Manager registry and `checked_path`; each secondary worker opens only its registered database in a spawned OS process, and `Store`'s per-database lease remains the exclusive same-world boundary. Pause, resume, restart and stop target one world ID. The selected primary runtime remains managed by `WorldManager`.
- Each simulation owns its world clock, store, activity, cognitive state and provider object. The supervisor does not share prompts, observations, conversation, memory or mutable simulation state.
- `InferenceBroker` accepts attributed requests only for a registered current runtime, admits one provider callback at a time, rejects a second outstanding request for the same resident, applies bounded priority aging, expires requests, supports targeted cancellation, caps queued requests at 64 by default, and rejects results if the runtime incarnation has since been retired. `status()` exposes queue depth, oldest wait, active request, completion/cancellation counts, queue bound and registered-runtime count.
- WATCHTOWER's management service now has a world-scoped `status_for(world)` / `perform_world(action, world, instance, data)` bridge contract. Overview cards carry each world's own health sample, and lifecycle controls use that world's instance and freshness state. The legacy bridge remains exclusive and refuses concurrent start.
- The default host startup now creates one inference broker and a `ProcessWorldWorkers` supervisor. Its already-selected primary simulation and additional registered process worlds submit decisions through the same serialized admission broker. Secondary worlds can be started and lifecycle-controlled without changing the primary selection.
- The default local owner API exposes authenticated world-scoped runtime status and lifecycle operations. WATCHTOWER `RuntimeBridge` uses this API for registered secondary worlds and advertises concurrency only when the live backend readiness response supports it; older backends remain fail-closed and single-world.
- CPU integration tests exercise Management → default `RuntimeBridge` → actual `LocalServer`, including process start, repeated pause/resume, restart, stop, injected failure and recovery of disposable secondary worlds while verifying the primary runtime remains alive.

## Compatibility and explicit limitations

The branch wires the multi-world host API and broker into the application code, but the candidate has not been installed or production-accepted. Current installed services and their permanent residents are unchanged. Existing services must not be assumed to support concurrent worlds until this branch is separately deployed and verified.

Secondary workers are spawned OS processes. Their PID, creation time, normalized executable, source fingerprint and sampled resources are verified and exposed. Child workers heartbeat through authenticated IPC; after three missed host heartbeats they stop through the normal Simulation/Store close path. A new supervisor does not automatically resume a world. The owner can explicitly restart a failed/stopped worker; the same database and resident identity are preserved. `ProcessWorldWorkers` will not forcibly terminate a live child at normal shutdown and reports failure if graceful stop times out.

The shared broker coordinates only the primary and secondary runtimes attached to this backend process. It does not coordinate separately launched YGGDRASIL installations or unrelated clients using the same Ollama endpoint. Per-worker RSS/CPU/thread telemetry is present, and inference queue saturation is bounded/refused, but there is no host-wide worker-count or memory admission cap. Per-world priority is configurable and scheduling uses aging; permanent-world priority is not automatically derived from world classification. Existing role, Origin, grant and durable-receipt checks remain in the established management routes. No phone/private-HTTPS or installed-application qualification was performed.

## Qualification boundaries

CPU/mock-only evidence is in [`../../../evidence/046-03/`](../../../evidence/046-03/). The final accelerated process harness used three independently created databases and controlled clocks; each accepted 200 mock actions. All 600 provider callbacks passed through one broker and observed maximum simultaneous provider callbacks of one. A separate process lifecycle test verified independent clocks, pause, failure isolation and explicit recovery. This does not prove real inference, GPU readiness, cross-installation coordination or production integration.

The final Chrome browser qualification paired a synthetic observe/mail/control grant against a loopback-only WATCHTOWER management service wired to the default `RuntimeBridge` and actual disposable `LocalServer`. Three world cards rendered; one secondary was paused while the other clock advanced, both were independently resumed, one secondary was restarted with a new PID/runtime while the other continued, and the primary remained active. It does not qualify the installed application, phone access, private HTTPS, production controls or concurrent real model requests.

No resident world, installed service, desktop shortcut, phone grant, network setting or real inference endpoint was touched. No real model/GPU requests occurred.

## Remaining boundary

This engineering qualification is isolated and CPU/mock only. The owner has not authorized production deployment, real-model/GPU testing, or changes to protected resident systems. Before any production activation, separately assess the absence of cross-installation inference coordination and host-wide worker memory admission. Installed application, phone/private HTTPS, and real model qualification remain separate gates.
