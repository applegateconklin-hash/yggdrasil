# YGG-046-03 concurrent-world runtime contract

Parent source: `639383b59543a0e009dcd7c1fe227d9757cb7358` on `codex/ygg-046-02-watchtower-management`.
Implementation branch: `codex/ygg-046-03-concurrent-worlds`.

## Contract implemented in this candidate

- World identity remains the World Manager's immutable 32-character ID. Each runtime also carries the installation ID, resident ID, and a fresh runtime-incarnation UUID.
- `WorldWorkers` uses the existing World Manager registry and `checked_path`; each worker opens only its registered database, and `Store`'s per-database lease remains the exclusive same-world boundary. Pause, resume, restart and stop target one world ID.
- Each simulation owns its world clock, store, activity, cognitive state and provider object. The supervisor does not share prompts, observations, conversation, memory or mutable simulation state.
- `InferenceBroker` accepts attributed requests only for a registered current runtime, admits one provider callback at a time, rejects a second outstanding request for the same resident, applies bounded priority aging, expires requests, supports targeted cancellation, caps queued requests at 64 by default, and rejects results if the runtime incarnation has since been retired. `status()` exposes queue depth, oldest wait, active request, completion/cancellation counts, queue bound and registered-runtime count.
- WATCHTOWER's management service now has a world-scoped `status_for(world)` / `perform_world(action, world, instance, data)` bridge contract. Overview cards carry each world's own health sample, and lifecycle controls use that world's instance and freshness state. The legacy bridge remains exclusive and refuses concurrent start.
- The default host startup now creates one inference broker and a `WorldWorkers` supervisor. Its already-selected primary simulation and additional registered worlds submit decisions through the same serialized admission broker. Secondary worlds can be started and lifecycle-controlled without changing the primary selection.
- The default local owner API exposes authenticated world-scoped runtime status and lifecycle operations. WATCHTOWER `RuntimeBridge` uses this API for registered secondary worlds and advertises concurrency only when the live backend readiness response supports it; older backends remain fail-closed and single-world.
- A CPU integration test exercises Management → default `RuntimeBridge` → actual `LocalServer`, including start, pause, resume, restart and stop of a secondary disposable world while verifying the primary runtime remains alive.

## Compatibility and explicit limitations

The branch wires the multi-world host API and broker into the application code, but the candidate has not been installed or production-accepted. Current installed services and their permanent residents are unchanged. Existing services must not be assumed to support concurrent worlds until this branch is separately deployed and verified.

`WorldWorkers` currently runs isolated simulation threads inside one supervisor process, not separate OS worker processes. The reported PID is the supervisor PID. Process creation identity, executable/source fingerprint, durable heartbeat/lease reconciliation after supervisor crash, automatic management-restart recovery, and per-worker resource accounting are not implemented. SQLite's existing lock does not substitute for these gates. Do not treat thread isolation as crash isolation.

The worker execution model is in-process threads, not isolated OS worker processes. PID+creation identity, executable/source fingerprint, durable heartbeat, automatic worker recovery after a host crash, and per-worker resource accounting are not implemented. The shared broker serializes inference within one backend process; it cannot coordinate another independently launched YGGDRASIL process or service using the same Ollama endpoint. Existing management role, Origin, device-grant and durable-receipt checks remain in established routes. Correspondence delivery through concurrent workers, abrupt crash recovery, stale-process cleanup, and management-service restart reconciliation remain unqualified.

## Qualification boundaries

CPU/mock-only evidence is in [`../../../evidence/046-03/`](../../../evidence/046-03/). The accelerated harness used three independent controlled simulation instances with separately seeded databases and clocks; each accepted 200 mock actions. All 600 provider callbacks passed through the same broker and observed maximum simultaneous provider callbacks of one. This proves the broker and simulation adapter function together under the controlled harness; it does not prove live wall-clock scheduling, OS-process recovery, real inference, GPU readiness or production integration.

The Chrome browser qualification paired a synthetic observe/mail/control grant against a loopback-only WATCHTOWER management service wired to the default `RuntimeBridge` and the actual disposable `LocalServer`. Three disposable world cards rendered; two secondary workers were paused independently and one resumed while another continued; the primary world remained active. It does not qualify the installed application, phone access, private HTTPS, production controls, OS-process recovery or concurrent real model requests.

No resident world, installed service, desktop shortcut, phone grant, network setting or real inference endpoint was touched. No real model/GPU requests occurred.

## Required next integration work

1. Replace in-process worker threads with a crash-isolated worker process boundary only if required by the accepted assignment contract; use a parent-owned broker transport, PID plus creation-time identity, runtime incarnation, heartbeat, durable lifecycle receipts and fail-closed startup reconciliation.
2. Qualify independent worker failure and recovery, management-service restart, lifecycle replay, correspondence isolation, stale response rejection, cross-installation inference scheduling, and world-clock independence.
3. Complete resource accounting and contention refusal for multiple simultaneous resident workers.
4. Re-run phone/private HTTPS checks and any installed application checks only under their separately authorized acceptance windows. No deployment or real model/GPU test is authorized by this assignment.
