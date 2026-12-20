# YGGDRASIL V1 Foundations

A persistent local world with one autonomous simulated inhabitant. The Windows backend owns the clock, world state and decision schedule. The browser displays the live world and gives Rigr visitor and administrator controls.

The [V1 Foundations plan](docs/program/V1-FOUNDATIONS/PLAN.md) and [progress register](docs/program/V1-FOUNDATIONS/PROGRESS.md) track the current candidate. The installed Genesis compatibility build has separate release evidence. Use [staged preservation](docs/program/V1-FOUNDATIONS/PRESERVATION.md) to qualify an existing world on a copy.

## Launch on Windows

1. Use Python 3.11 or newer with SQLite JSON support, Google Chrome, and the Windows Ollama installation. The runtime uses the Python standard library.
2. Double-click `Install-Yggdrasil-Shortcut.cmd` once to install or repair **YGGDRASIL** on your Windows Desktop.
3. Double-click **YGGDRASIL** on the Desktop. It checks the configured local model, starts or reconnects to the backend, and opens a dedicated Chrome application window. The launcher can start the installed Ollama endpoint if needed. The first decision may take longer while Ollama loads the model.

On the owner machine the shortcut is already installed. Closing the Chrome app window leaves the world running. Use **Administrator → Stop simulation** to save and shut down. [Desktop setup, settings and logs](docs/desktop.md).

Alternative launch and isolated database examples

```powershell
python -m yggdrasil --open
.\Launch-Yggdrasil.cmd --no-open --port 8767 --data data\experiment\world.sqlite3
```

The default world is `data\world.sqlite3`. Explicitly initialize an empty default installation once with `python -m yggdrasil --initialize-world`. A configured missing world needs recovery or a deliberately created new world. For a console launch, **Ctrl+C** also saves and shuts down.

## Operating modes

- **Observer** shows activity, the inhabitant’s self-description, recent events and creations. **Follow inhabitant** zooms and follows their position. Select a room or object on the map to inspect it.
- On Windows or WATCHTOWER, open **Observer → Events → Export inhabitant actions (CSV)** to download the selected world’s complete inhabitant action log. The file includes timestamps, action types, summaries and recorded details.
- In the local **Administrator** view, choose **Export complete resident history (XLSX)** for one workbook with linked event, decision, journal, memory, reading, correspondence, project, inventory, movement, performance and error history. See [resident history export](docs/resident-history-export.md).
- Optional [prospective memory](docs/prospective-memory.md) lets residents explicitly save and later reconsider their own intentions. It is disabled by default on existing worlds and requires a staged schema-19 upgrade.
- **Visitor** enters as Rigr at the South Gate. Use the arrow keys, WASD or the map’s direction pad to move. Approach the inhabitant to send a message. In **Interact**, select a nearby object to read from the archive, search the terminal or open shared creations. The world continues its ordinary decision schedule while you visit. Choose **I have to go** in Conversation to leave and return to Observer.
- **Administrator** pauses or resumes autonomy, runs a single decision while paused, lists local models, and changes decision intervals and inference budgets. Use [World Manager](docs/world-manager.md) for checkpoints, restart, separate worlds, fresh awakening, and switching. Use [Foundry](docs/foundry.md) for material deliveries. Device approvals and shutdown remain under administrator controls.
- **WATCHTOWER Test Lab** has its own Windows desktop shortcut and lightweight local UI, separate from the resident world. See [Test Lab operation](docs/operations/TEST-LAB.md) for installation, cleanup, resource limits and launch steps. The embedded Administrator panel and an explicitly approved WATCHTOWER **lab** grant remain supported.
- **World Laboratory candidate** supports an empty registry, independent TEST/PERMANENT worlds, matched disposable starting states, per-world journal allowances, and validated model/cognition configuration exchange with Test Lab. See [World Manager](docs/world-manager.md). This engineering branch is not installed for owner worlds; the legacy-data reset and production activation still require separate approval.

See [Architecture and persistence](docs/architecture.md), [World and actions](docs/world.md), [local and private access](docs/watchtower.md), [Internet Archive reading](docs/internet-archive.md), and [Isolation](docs/isolation.md).

## Qualification commands

On Windows, the full suite needs IANA time zone data for the Shared Sky tests. If the test interpreter lacks it, install `tzdata` in that environment with `python -m pip install tzdata`.

```powershell
python -m unittest discover -v
python -m tools.smoke --output evidence/runs/new-smoke --seconds 1800
```

For browser qualification with an existing Chrome installation, install the optional test dependency into a project-local virtual environment.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install tzdata playwright==1.66.0
.venv\Scripts\python.exe -m tools.browser_qualify --output evidence/runs/new-browser
.venv\Scripts\python.exe -m tools.render_qualify evidence/runs/new-render
.venv\Scripts\python.exe -m tools.world_manager_qualify evidence/runs/new-world-manager
.venv\Scripts\python.exe -m tools.live_qualify --browser --output evidence/runs/new-live
```

Run the smoke and live qualification sequentially. Both run on isolated SQLite worlds and use the existing Ollama endpoint. The live check reports which actions the model chose in its bounded scenarios. The browser and renderer checks use deterministic providers. The renderer check measures a 60-second pan per viewport using desktop and touch-emulated Chrome. Output directories must be new. The [M10 integration evidence](evidence/v1/M10/README.md) records the V1 candidate.

The Windows launcher checks require the optional Pillow dependency and use disposable endpoints. Run `.venv\Scripts\python.exe -m tools.windows_shortcut_qualify evidence/runs/new-native-window` during an authorized desktop window. Run `.venv\Scripts\python.exe -m tools.startup_diagnostics_qualify evidence/runs/new-startup-diagnostics` for the diagnostic dialogs on a separate Windows desktop.

The unattended runner records sampled timings, activity, host and provider diagnostics, SQLite integrity, and an owned-process restart check. Both real-model runners accept `--ollama-port` to select a compatible local endpoint. Use the endpoint only when it is available for exclusive qualification.

On the owner’s Windows host, `python -m tools.qualify_cpu_ollama evidence/runs/private/new-cpu-smoke endurance` runs a 30-minute disposable trial using installed local weights on a separate CPU-only Ollama process. It verifies isolation from the running Genesis service and records CPU and memory caps. [Measured endurance](evidence/v1/M10/cpu-endurance.md).

## Release status

The [acceptance register](docs/program/V1-FOUNDATIONS/ACCEPTANCE.md) defines qualification. Real-device tests, exclusive real-inference endurance, and production activation are tracked separately. [Future Foundry and embodiment design](docs/design/FOUNDRY-MOBILE-MATERIALS-AMENDMENT-003.md) remains a backlog.
