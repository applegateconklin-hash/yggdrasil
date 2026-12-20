# Resident computing prototype

This branch carries the independent 046-05A computing prototype and 046-05B hardening work. It does not modify the YGGDRASIL application, start a model, use the GPU, or grant Vesper program execution. [ExecutionAdapterV1](EXECUTION-ADAPTER-V1.md), [ResidentComputeBridgeV1](RESIDENT-COMPUTE-BRIDGE-V1.md), [ProjectStateV1](PROJECT-STATE-V1.md), and [OwnerGamePlayerV1](OWNER-GAME-PLAYER-V1.md) are the integration boundaries. The complete [046-05A assignment](ASSIGNMENT-046-05A.md) and [046-05B assignment](ASSIGNMENT-046-05B.md) are preserved here.

## Run it in an isolated development checkout

On Windows 11 x64, from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-deps -r tools\resident_compute\requirements-benchmark.txt
.\.venv\Scripts\python.exe -m tools.resident_compute.bootstrap_runtime
.\.venv\Scripts\python.exe -m unittest discover -s tests/resident_compute -v
.\.venv\Scripts\python.exe -m tools.resident_compute.bridge_demo evidence\046-05b\bridge-demo.json
.\.venv\Scripts\python.exe -m tools.resident_compute.benchmark evidence\046-05b\benchmark-final-quota-host.json
.\.venv\Scripts\python.exe -m tools.resident_compute.demo evidence\046-05a\demo.json
.\.venv\Scripts\python.exe -m tools.resident_compute.isolation_probe evidence\046-05a\isolation.json
.\.venv\Scripts\python.exe -m tools.resident_compute.benchmark evidence\046-05a\benchmark.json
```

The bootstrap downloads release archives into ignored `resident_compute/.runtime/`, validates pinned SHA-256 digests, and extracts them locally. It does not install a Windows feature, driver, service or system package. The adapter itself needs only the host Python 3.12 standard library for control; **resident source runs only inside CPython WASI**. `psutil` is used solely by the benchmark script. If the runtime is missing or a digest differs, `execute` returns `sandbox_unavailable`.

## Architecture

```mermaid
flowchart LR
  C[Future authenticated integration] --> A[ExecutionAdapterV1]
  A --> D[(Per-environment SQLite files and revisions)]
  A --> S[Supervisor and receipts]
  S --> W[Embedded Wasmtime 46 quota host]
  W --> P[CPython 3.13 WASI]
  P --> T[In-memory quota VFS and private snapshot]
```

Each call checks synthetic installation/world/resident/environment identity and carries a request ID. A durable operation receipt detects retries and changed-payload conflicts. Each environment has its own SQLite database and OS file lease. SQLite transactions, WAL, full synchronous writes and file/revision SHA-256 checks support restart and interrupted-write recovery. A project has hierarchical virtual paths and named revisions. Execution copies its project into a fresh private staging tree. Embedded Wasmtime mounts a custom in-memory VFS and checks each write, truncate and resize atomically against file, aggregate storage, file-count and directory-count limits. Closed writable files and directory mutations trigger an atomic private stage snapshot so save files survive worker interruption while waiting for input. Final import rechecks every file and the aggregate quota. The Python library is extracted from a pinned archive into that stage; neither source checkout nor owner data is preopened to WASI.

The WASI guest receives `/sandbox` only. The embedded Wasmtime host supplies an explicit guest environment with `PYTHONHOME` and no network capability. Linear memory is capped at 128 MiB and fuel at 10 billion units. The supervisor defaults to 120 seconds cumulative active execution, 3,600 seconds idle input and 3,600 seconds overall session lifetime. It separately accounts resident inference, owner interaction and explicit process suspension. On Windows, a per-worker Job Object caps native committed process memory at 512 MiB; the worker is created suspended and resumed only after assignment. The supervisor caps accumulated output at 64 KiB and each result at 16 KiB, checks files (64 total, 256 KiB each, 2 MiB live project), revision history (32 snapshots, 8 MiB total), two concurrent workers per runtime instance and one pending `input()` request. Guest project writes are hard-bounded in memory before mutation. Atomic host snapshots may briefly use one additional project-sized staging tree; disk-full failure during snapshot replacement still needs qualification.

`input()` is instrumented only to report `waiting_for_input`. This instrumentation is an observation aid, not a security boundary. A direct `sys.stdin.readline()` can still receive piped input but may be reported as `running`. Cancellation kills the native quota-host worker independently of a resident model. A game can persist `save.json`; the adapter does not claim arbitrary Python heap snapshots. [046-05A qualification](QUALIFICATION-046-05A.md) records the initial prototype, and [046-05B qualification](QUALIFICATION-046-05B.md) records hardening evidence and remaining limitations.

## Synthetic action sequence

```python
from pathlib import Path
from resident_compute import ExecutionAdapterV1, WasiRuntime

assets = Path("resident_compute/.runtime")
runtime = WasiRuntime(None,
                      assets / "python-wasi/python.wasm", assets / "python-wasi/lib")
adapter = ExecutionAdapterV1.create_environment(Path("<private synthetic root>"),
                                                 "mock-install", "mock-world", "mock-resident", runtime)
project_id = adapter.create_project(adapter.context(), "first_game")["project_id"]
written = adapter.write_file(adapter.context(), project_id, "main.py", "if True print(1)\n")
execution_id = adapter.execute(adapter.context(), project_id, "main.py")["execution_id"]
# Poll inspect_execution; read_output returns the real SyntaxError traceback.
adapter.edit_file(adapter.context(), project_id, "main.py", written["sha256"],
                  1, 1, "print(input('Name? '))\n")
execution_id = adapter.execute(adapter.context(), project_id, "main.py")["execution_id"]
# After inspect_execution reports waiting_for_input, call supply_input.
adapter.supply_input(adapter.context(), execution_id, "Sol")
# Read output, save_revision, close_environment, then open_environment and restore_revision.
```

The future resident action layer should pass one bounded adapter operation per decision, use `read_file` with line ranges and an expected SHA-256 for `edit_file`, and paginate console output by sequence cursor. A normal game player can receive only stdout events; programming mode may show stderr and traceback. This branch provides no HTTP listener, phone UI or authorization grants.

## Runtime selection

| Candidate | Result for this assignment |
| --- | --- |
| CPython WASI + Wasmtime | Selected. Genuine Python, standard library, stdin/stdout/stderr and interactive `input()` worked on the target host. WASI preopens and explicit network denial provide a small guest capability surface. |
| Dedicated Linux VM | A credible stronger OS boundary, but enabling virtualization/VM facilities or installing a guest requires separate owner approval. Not changed here. |
| Windows host Python subprocess, builtin or AST filter | Cannot confine untrusted Python to approved files and services; rejected as an execution boundary. |
| Docker/WSL | WSL is not installed on this host and Docker/Podman were not present. Installing them would change host configuration. Not required for the working WASI candidate. |

## Dependency and license inventory

| Item | Source and exact artifact | Validation | License |
| --- | --- | --- | --- |
| Wasmtime 46.0.3 and wasi-common 46.0.3 | `tools/resident_compute/quota_wasi_host/Cargo.toml` / `Cargo.lock`; crates from crates.io | Exact versions and registry checksums pinned by `Cargo.lock`; native host built with the script below | Apache-2.0 WITH LLVM exception |
| CPython 3.13.15 WASI SDK 24 | [Brett Cannon's CPython WASI build release](https://github.com/brettcannon/cpython-wasi-build/releases/tag/v3.13.15), `python-3.13.15-wasi_sdk-24.zip` | Archive SHA-256 `67e1c32a85d5e0600c0939f5fd4023ca0127f1a9e81f5499697467bda67af78d`; `python.wasm` `706dcc16b2eeb89628b774de9fb6841896aa11e2d20b1ec40d70e5e968a43157` | Python Software Foundation License; bundled `LICENSE`. This binary build is from a CPython core developer, not an official python.org binary. |
| psutil 7.2.2 Windows x64 wheel | [PyPI project](https://pypi.org/project/psutil/7.2.2/) | Wheel SHA-256 `eb7e81434c8d223ec4a219b5fc1c47d0417b12be7ea866e24fb5ad6e84b3d988` from PyPI metadata; project-local `.venv` only | BSD-3-Clause |
| Rust 1.100.1 x86_64-pc-windows-msvc | Official static.rust-lang.org rustup bootstrap, project-local `.toolchain` | rustup-init SHA-256 pinned in `build_quota_wasi_host.py`; exact rustc version checked before build | MIT / Apache-2.0 |
| Host Python | Existing workstation interpreter for adapter control and tests | Project-local Python environment; no resident program is run by host CPython | Python Software Foundation License |

The reference library contains original short examples and descriptions written for this prototype. The existing YGGDRASIL 100-book collection was neither read nor changed.

## Integration instructions and open questions

1. Review the adapter contract and map authoritative installation/world/resident/runtime IDs and request IDs from an authenticated action layer. Maintain a separate player grant that returns only game stdout and accepted input prompts.
2. Select a private per-world computer root and add its SQLite databases to reviewed world backup, restore, lineage and migration procedures. The prototype's synthetic path is intentionally caller-selected and not an application default.
3. Pass one shared `WasiRuntime` supervisor to all resident environments so its two-worker cap applies across them. Review a host-wide scheduling policy before larger concurrency.
4. Keep future `yggworld` requests behind a separate simulation-owned capability broker. Version 1 grants no world mutation.
5. Independently review the Windows Job Object assignment window, runtime supply-chain policy, and sandbox escape surface before resident or owner-facing activation.

No integration changes should be cherry-picked implicitly into the source-convergence line. A subsequent exact integration assignment should reconcile this branch with the then-current application source and qualify preservation and grants separately.
