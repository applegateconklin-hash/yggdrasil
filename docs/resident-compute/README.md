# Resident computing prototype

This branch carries the independent 046-05A computing prototype and 046-05B hardening work. It does not modify the YGGDRASIL application, start a model, use the GPU, or grant Vesper program execution. [ExecutionAdapterV1](EXECUTION-ADAPTER-V1.md) and [ResidentComputeBridgeV1](RESIDENT-COMPUTE-BRIDGE-V1.md) are the integration boundaries. The complete [046-05A assignment](ASSIGNMENT-046-05A.md) and [046-05B assignment](ASSIGNMENT-046-05B.md) are preserved here.

## Run it in an isolated development checkout

On Windows 11 x64, from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-deps -r tools\resident_compute\requirements-benchmark.txt
.\.venv\Scripts\python.exe -m tools.resident_compute.bootstrap_runtime
.\.venv\Scripts\python.exe -m unittest discover -s tests/resident_compute -v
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
  S --> W[Wasmtime process]
  W --> P[CPython 3.13 WASI]
  P --> T[Disposable project tree]
```

Each call checks synthetic installation/world/resident/environment identity and carries a request ID. A durable operation receipt detects retries and changed-payload conflicts. Each environment has its own SQLite database and OS file lease. SQLite transactions, WAL, full synchronous writes and file/revision SHA-256 checks support restart and interrupted-write recovery. A project has hierarchical virtual paths and named revisions. Execution copies its project into a fresh private staging tree; after termination, regular files are checked against quotas and atomically imported. The Python library is extracted from a pinned archive into that same disposable staging root. Neither source checkout nor owner data is preopened to WASI.

The WASI guest receives `/sandbox` only. Wasmtime runs with no inherited host environment, network, TCP, UDP, HTTP or neural-network capability. Its linear memory is capped at 128 MiB and fuel at 10 billion units. The supervisor defaults to 120 seconds cumulative active execution, 3,600 seconds idle input, and 3,600 seconds overall session lifetime. On Windows, a per-worker Job Object caps native committed process memory at 512 MiB; the worker is created suspended and resumed only after assignment. The supervisor caps accumulated output at 64 KiB and each result at 16 KiB, checks files (64 total, 256 KiB each, 2 MiB live project), revision history (32 snapshots, 8 MiB total), two concurrent workers per runtime instance and one pending `input()` request. The live storage scan has measured overshoot (about 0.2–1.4 MiB in stress samples with a 4 KiB quota) and is not a strict hard quota. Do not use this boundary for adversarial or production storage guarantees.

`input()` is instrumented only to report `waiting_for_input`. This instrumentation is an observation aid, not a security boundary. A direct `sys.stdin.readline()` can still receive piped input but may be reported as `running`. Cancellation kills the Wasmtime worker independently of a resident model. A live stage scan stops oversize files, with final quota checks before import. A game can persist `save.json`; the adapter does not claim arbitrary Python heap snapshots. [046-05A qualification](QUALIFICATION-046-05A.md) records the initial prototype, and [046-05B qualification](QUALIFICATION-046-05B.md) records hardening evidence and remaining limitations.

## Synthetic action sequence

```python
from pathlib import Path
from resident_compute import ExecutionAdapterV1, WasiRuntime

assets = Path("resident_compute/.runtime")
runtime = WasiRuntime(assets / "wasmtime/wasmtime-v51.0.2-x86_64-windows/wasmtime.exe",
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
| Wasmtime 51.0.2 Windows x64 | [Bytecode Alliance release](https://github.com/bytecodealliance/wasmtime/releases/tag/v51.0.2), `wasmtime-v51.0.2-x86_64-windows.zip` | Archive SHA-256 `a6f7ecb37e22c52475e2a42577cb3b6ddc6ed5e87647db59a871f18ecb5675bf`; executable `7442de3425eea8e3ddb037ab20a48cfe3934fa4e440bb77bb109228bf6353115` | Apache-2.0 with LLVM exception (see bundled `LICENSE`) |
| CPython 3.13.15 WASI SDK 24 | [Brett Cannon's CPython WASI build release](https://github.com/brettcannon/cpython-wasi-build/releases/tag/v3.13.15), `python-3.13.15-wasi_sdk-24.zip` | Archive SHA-256 `67e1c32a85d5e0600c0939f5fd4023ca0127f1a9e81f5499697467bda67af78d`; `python.wasm` `706dcc16b2eeb89628b774de9fb6841896aa11e2d20b1ec40d70e5e968a43157` | Python Software Foundation License; bundled `LICENSE`. This binary build is from a CPython core developer, not an official python.org binary. |
| psutil 7.2.2 Windows x64 wheel | [PyPI project](https://pypi.org/project/psutil/7.2.2/) | Wheel SHA-256 `eb7e81434c8d223ec4a219b5fc1c47d0417b12be7ea866e24fb5ad6e84b3d988` from PyPI metadata; project-local `.venv` only | BSD-3-Clause |
| Host CPython 3.12.10 | Existing workstation interpreter, used for adapter control and tests | Version observed by `.venv/Scripts/python.exe --version` | Python Software Foundation License |

The reference library contains original short examples and descriptions written for this prototype. The existing YGGDRASIL 100-book collection was neither read nor changed.

## Integration instructions and open questions

1. Review the adapter contract and map authoritative installation/world/resident/runtime IDs and request IDs from an authenticated action layer. Maintain a separate player grant that returns only game stdout and accepted input prompts.
2. Select a private per-world computer root and add its SQLite databases to reviewed world backup, restore, lineage and migration procedures. The prototype's synthetic path is intentionally caller-selected and not an application default.
3. Pass one shared `WasiRuntime` supervisor to all resident environments so its two-worker cap applies across them. Review a host-wide scheduling policy before larger concurrency.
4. Keep future `yggworld` requests behind a separate simulation-owned capability broker. Version 1 grants no world mutation.
5. Independently review the Windows Job Object assignment window, runtime supply-chain policy, and sandbox escape surface before resident or owner-facing activation.

No integration changes should be cherry-picked implicitly into the source-convergence line. A subsequent exact integration assignment should reconcile this branch with the then-current application source and qualify preservation and grants separately.
