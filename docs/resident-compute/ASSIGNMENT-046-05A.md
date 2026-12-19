# YGG-046-05A — independent resident Python sandbox and execution feasibility

Authoritative owner assignment, supplied in full during this engineering session. Owner: Matthew. Coordinator: RIGR. Engineering role: Codex B, resident computing. Model specified: GPT-6, Sol, high reasoning. Mode: implementation and qualification. This file preserves the requirements and mandatory acceptance checklist for future sessions.

## Source and ownership

- Base and exact remote source parent: `ef31ab9a4c3216583e0694d63a03763987c25d3c`, branch `codex/ygg-046-01-source-convergence`. Tested application source in that lineage: `85f429634627a1fd4535a8359a37ea89740f31c9`.
- Independent implementation branch: `codex/ygg-046-05a-python-sandbox` in an isolated worktree. Read the 046-01 source matrix and versioned contracts.
- Own only `resident_compute/`, `tests/resident_compute/`, `docs/resident-compute/`, and `tools/resident_compute/`, with minimal repository housekeeping if needed. Do not change shared application entry points, simulation, production configuration, dependency manifests, WATCHTOWER, World Manager, Test Lab, Midgard, or the main application line. Application integration is a later assignment.
- Codex A works independently on 046-02 WATCHTOWER management; do not wait for it. Publish a separately reviewable branch. No production or GPU changes.

## Objective and host boundary

Build a functioning independently testable engine in which a synthetic resident can write, run, debug, save and interact with genuine Python programs. Future residents may create software, games, tools and experiments in separately persistent worlds. No real model, resident world, production service, owner file, or installed Vesper state is needed or authorized. The Windows 11 Home x64 workstation has an i7-14700K, 128 GiB RAM and RTX 4090. Use CPU only, bounded CPU/RAM, private disposable roots, and project-local dependencies. Do not install system-wide dependencies, enable Windows features, reboot, alter virtualization, drivers, networking or security settings. Ordinary project-local downloads from verified release sources are authorized.

## Execution and containment

Investigate CPython for WASI under Wasmtime first. Measure actual Python execution, stdin/stdout/stderr, interactive input, exceptions, tracebacks, persistent files, standard library, CPU/memory/storage/output limits, cancellation, determinism and host isolation. Compare with a dedicated Linux VM and credible local alternatives. Host Python subprocesses, restricted builtins, AST filters and Python permission checks do not supply the security boundary. If WASI misses an essential requirement, record measured evidence and consider a stronger alternative. A VM requiring host changes stays a documented fallback pending separate authority. Never silently run resident source on unrestricted host Python.

The guest must have no direct access to host files, other worlds/residents, credentials, Git, production databases/configuration, host networking/Internet/management services/Ollama, administration, printers, clipboard or host processes. Do not inherit sensitive host variables. Qualify with disposable defensive tests. Distinguish runtime guarantees, supervisor checks and unverified properties. No unauthenticated execution server.

## Versioned adapter and identity

Provide `ExecutionAdapterV1` independent of inference and simulation. Operations: create/inspect/close/destroy a disposable environment; create/list/open a project; create/read/edit/list/rename/delete files; save/list/compare/restore revisions; execute/supply input/read output/inspect/errors/interrupt/terminate; save/resume supported program state; inspect resource use; import/export safely; list/search/open/bookmark bounded Python reference topics. Use structured, bounded, versioned results and operation receipts.

Every operation carries installation, world, resident, environment, operation and request attribution, plus project, revision, execution and runtime incarnation IDs where applicable. Mock identities are used in independent tests. The integration owner later authenticates and maps them to real identities. Keep a reserved future `from yggworld import world` interface for independently validated, restricted object/building/terrain/sensor/device/blueprint/event operations. Do not implement real world mutation or let resident code touch world databases.

## Files and programming lifecycle

Provide a persistent resident-owned hierarchical virtual project tree, configurable quotas, atomic writes, interrupted-write recovery, versioned history, and safe non-executing import/export. A synthetic resident must create a project and `main.py`, run it, see actual output, receive a genuine syntax diagnostic, edit it, receive a genuine runtime exception, edit again, save a working revision, close/restart/recover, rerun, compare revisions and restore a working revision. Do not fabricate interpreter success or tracebacks.

Support bounded file excerpts and line ranges, incremental/explicit replacement with expected revision checks, structured errors, bounded traceback retrieval, metadata-derived file summaries, project status, paginated console and reliable receipts. Supply an example action sequence spanning multiple decisions; no real model inference.

## Game and documentation demonstration

Create a deterministic original Python text game and actually run it in the isolated runtime. Demonstrate initial output, explicit waiting/input attribution, several turns, invalid input, victory, replay, game-authored save/reload, cancellation and project recovery after service restart. Distinguish game save files from unsupported arbitrary interpreter snapshots. Keep programming/debugging output separate from ordinary player output. Owner WATCHTOWER play is a future integration, with no phone work now.

Provide a bounded local reference interface for topic listing, keyword search, excerpts, version, supported modules/functions, examples and bookmarks. Focus on the selected Python and standard library, use appropriately licensed material, do not revive retired starter books or change the 100-book catalog.

## Limits and multi-resident behavior

Recommend justified conservative defaults for working memory, CPU, elapsed and idle time, project storage, file size/count, output per result, accumulated console, concurrent programs and pending inputs. Idle input must not burn continuous CPU. Supervisor cancellation is independent of the resident model. Return authoritative reasons: completed, waiting, user/resident cancellation, timeout, memory/output/storage limit, runtime error, sandbox unavailable and service interruption. Programs cannot change limits or self-grant capabilities.

Demonstrate at least two synthetic environments with separate project trees, revision histories, sessions, input/output, accounting and recovery. Equal project and file names must coexist. Killing one program cannot kill the other, and a failing program cannot corrupt another project. No unfinished multi-world scheduler dependency.

## Mandatory automated qualification checklist

- [ ] Basic Python arithmetic; stdout; stderr; genuine syntax and runtime errors.
- [ ] Interactive input, invalid input, multiple sequential inputs, game completion, save/reload and cancellation.
- [ ] Execution timeout, memory budget, storage quota and output budget.
- [ ] Project creation, incremental editing, revision mismatch and restoration.
- [ ] Service restart and interrupted-write recovery.
- [ ] Multiple synthetic residents, resident data isolation and correct request attribution.
- [ ] Corrupted project handling, sandbox unavailable behavior and clean worker shutdown.

Record actual runtimes and resources using disposable synthetic fixtures. Publish a focused regression suite independently runnable by the integration engineer. Measure cold and warm interpreter startup where supported, basic run and interactive latency, idle CPU, peak memory, persistent storage, concurrent overhead, cancellation and recovery. Mark estimates separately from observations; give repeatable benchmark instructions and a grounded lightweight-capacity recommendation. Do not infer GPU model capacity.

## Deliverables and dispositions

Publish exact branch/commit/parent with verified remote readback; contract; working prototype; game; persistence/revisions; automated suite; isolation/resource evidence; performance; dependency/licensing inventory; remaining limits; integration instructions; recommended next assignment. Give separate PASS/FAIL/BLOCKED dispositions for adapter functionality, real Python, interactive support, persistence, resource enforcement, isolation, multi-resident separation, application integration and production readiness. Do not self-certify independent audit or activate/install the result. Do not modify Vesper or start a permanent resident. Do not automatically start unrelated follow-up work.
