# YGG-046-03 concurrent-world runtime contract

Parent source: `639383b59543a0e009dcd7c1fe227d9757cb7358` on `codex/ygg-046-02-watchtower-management`.
Implementation branch: `codex/ygg-046-03-concurrent-worlds`.

## Contract implemented in this candidate

- World identity remains the World Manager's immutable 32-character ID. Each runtime also carries the installation ID, resident ID, and a fresh runtime-incarnation UUID.
- `WorldWorkers` uses the existing World Manager registry and `checked_path`; each worker opens only its registered database, and `Store`'s per-database lease remains the exclusive same-world boundary. Pause, resume, restart and stop target one world ID.
- Each simulation owns its world clock, store, activity, cognitive state and provider object. The supervisor does not share prompts, observations, conversation, memory or mutable simulation state.
- `InferenceBroker` accepts attributed requests only for a registered current runtime, admits one provider callback at a time, rejects a second outstanding request for the same resident, applies bounded priority aging, expires requests, supports targeted cancellation, caps queued requests at 64 by default, and rejects results if the runtime incarnation has since been retired. `status()` exposes queue depth, oldest wait, active request, completion/cancellation counts, queue bound and registered-runtime count.
- WATCHTOWER's management service now has a world-scoped `status_for(world)` / `perform_world(action, world, instance, data)` bridge contract. Overview cards carry each world's own health sample, and lifecycle controls use that world's instance and freshness state. The legacy bridge remains exclusive and refuses concurrent start.

## Compatibility and explicit limitations

This is not yet a production runtime integration. The current application entry point in `server.py` still constructs one direct `Ollama` simulation; it does not instantiate the shared broker or `WorldWorkers`. The deployed/default `RuntimeBridge` still reports one active runtime. Therefore production world workers do not yet share inference admission, and no existing permanent runtime can be safely co-scheduled by this candidate.

`WorldWorkers` currently runs isolated simulation threads inside one supervisor process, not separate OS worker processes. The reported PID is the supervisor PID. Process creation identity, executable/source fingerprint, durable heartbeat/lease reconciliation after supervisor crash, automatic management-restart recovery, and per-worker resource accounting are not implemented. SQLite's existing lock does not substitute for these gates. Do not treat thread isolation as crash isolation.

The management bridge extension is exercised through a disposable bridge fixture, not the installed/default management service. Existing management role, CSRF, Origin, device-grant and durable-receipt checks remain in their established routes and regression tests; this candidate does not add a production multi-world control API. Correspondence delivery through concurrent workers, concurrent restart recovery, stale-process cleanup, and management-service restart reconciliation remain unqualified.

## Qualification boundaries

CPU/mock-only evidence is in [`../../../evidence/046-03/`](../../../evidence/046-03/). The accelerated harness used three independent controlled simulation instances with separately seeded databases and clocks; each accepted 200 mock actions. All 600 provider callbacks passed through the same broker and observed maximum simultaneous provider callbacks of one. This proves the broker and simulation adapter function together under the controlled harness; it does not prove live wall-clock scheduling, OS-process recovery, real inference, GPU readiness or production integration.

The Chrome browser qualification paired a synthetic observe/mail/control grant against a loopback-only temporary management service. Three disposable world cards rendered; two active workers were paused independently and one resumed while another continued. It does not qualify actual installed WATCHTOWER, phone access, production controls or concurrent real model requests.

No resident world, installed service, desktop shortcut, phone grant, network setting or real inference endpoint was touched. No real model/GPU requests occurred.

## Required next integration work

1. Move world-worker ownership to the authoritative host runtime and route the existing selected-world simulation through the same broker; do not leave the primary provider outside admission control.
2. Implement an OS-process worker boundary with a parent-owned broker transport, PID plus creation-time identity, runtime incarnation, heartbeat, durable targeted lifecycle receipts and fail-closed startup reconciliation.
3. Add the authenticated host API consumed by the default `RuntimeBridge`; scope observe, mail and control per world without altering existing grant semantics.
4. Qualify independent worker restart, abrupt worker failure/recovery, management-service restart, lifecycle replay, correspondence isolation, stale response rejection after actual process replacement, and world-clock independence.
5. Re-run installed/default WATCHTOWER browser qualification only after the host integration is complete. No deployment or real model/GPU test is authorized by this assignment.
