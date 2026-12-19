# YGGDRASIL Genesis

A persistent local world with one autonomous simulated inhabitant. The Windows backend owns the clock, world state and decision schedule. The browser displays the live world and gives Rigr visitor and administrator controls.

The [V1 Foundations plan](docs/program/V1-FOUNDATIONS/PLAN.md) and [progress register](docs/program/V1-FOUNDATIONS/PROGRESS.md) track the proposed expansion. This compatibility build seeds the local library exclusively from the verified 100-book [Vesper Library Expansion 001](docs/library-seed-transition-042.md), adds [Internet Archive reading](docs/internet-archive.md), and uses the existing Windows desktop launcher.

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

The default world is `data\world.sqlite3`. For a console launch, **Ctrl+C** in that console also saves and shuts down.

## Operating modes

- **Observer** shows activity, the inhabitant’s self-description, recent events and creations. The Internet Archive panel shows reading progress, sources and authored notes. **Follow inhabitant** zooms and follows their position. Select a room or object on the map to inspect it.
- **Visitor** enters as Rigr at the South Gate. The arrow keys, WASD and the map’s direction pad walk through the paths and rooms. Approach the inhabitant to send a message. In **Interact**, select a nearby object to read from the archive, search the terminal or open shared creations. The world continues its ordinary decision schedule while you visit. Choose **Leave world** to remove your avatar when you are done visiting.
- **Administrator** pauses or resumes autonomy, runs a single decision while paused, lists local models, and changes decision intervals and inference budgets. It also saves snapshots, restores earlier worlds, shows event history and stops the server. Pause before restoring. The restore operation saves a snapshot of the current state first.

See [Architecture and persistence](docs/architecture.md), [World and actions](docs/world.md), and [Isolation](docs/isolation.md).

## Qualification commands

```powershell
python -m unittest discover -v
python -m tools.smoke --output evidence/runs/new-smoke --seconds 1800
```

For browser qualification with an existing Chrome installation, install the optional test dependency into a project-local virtual environment.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install playwright==1.66.0
.venv\Scripts\python.exe -m tools.browser_qualify --output evidence/runs/new-browser
.venv\Scripts\python.exe -m tools.live_qualify --browser --output evidence/runs/new-live
```

Run the smoke and live qualification sequentially. Both run on isolated SQLite worlds and use the existing Ollama endpoint. The deterministic browser check uses a mock provider. The live check reports which actions the model chose in its bounded scenarios. Output directories must be new. [Genesis qualification](evidence/README.md) and [Windows desktop qualification](evidence/desktop/README.md) record the observed results.

## Next development

1. Measure long-running behavioral variety on multiple seeded-from-empty worlds and across local models. Improve retrieval and exposure to prior unfinished projects using those results.
2. Add owner-facing memory and project history views with source-event links, along with artifact editing and a physical inventory view.
3. Extend the versioned world contract for a second resident or a separate renderer after profiling prompt size, scheduler behavior, and world contention.
