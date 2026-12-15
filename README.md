# YGGDRASIL Genesis

A persistent local world with one autonomous simulated inhabitant. The Windows backend owns the clock, world state and decision schedule. The browser displays the live world and gives Rigr visitor and administrator controls.

## Launch on Windows

1. Use Python 3.11 or newer with SQLite JSON support. The application uses the Python standard library and has no runtime packages to install.
2. Keep the existing Ollama service running at 127.0.0.1 on port 11434. Verify `ollama list` includes `qwen3.8:27b` or select another installed local model under Administrator. YGGDRASIL never downloads a model.
3. Double-click `Launch-Yggdrasil.cmd` or run `.\Launch-Yggdrasil.cmd` from PowerShell. The launcher opens [Birch Crossing](http://127.0.0.1:8765/) and keeps the backend in its console. On a fresh world, the first generation may take longer while Ollama loads the model.

Alternative launch and isolated database examples

```powershell
python -m yggdrasil --open
.\Launch-Yggdrasil.cmd --no-open --port 8767 --data data\experiment\world.sqlite3
```

The default world is `data\world.sqlite3`. Close the browser whenever you want. For a clean shutdown, use **Administrator → Stop simulation** and confirm, or press **Ctrl+C** in the launch console.

## Operating modes

- **Observer** shows activity, the inhabitant’s self-description, recent events and creations. **Follow inhabitant** zooms and follows their position. Select a room or object on the map to inspect it.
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

Run the smoke and live qualification sequentially. Both run on isolated SQLite worlds and use the existing Ollama endpoint. The deterministic browser check uses a mock provider. The live check reports which actions the model chose in its bounded scenarios. Output directories must be new. [Qualification evidence](evidence/README.md) records the observed results.

## Next development

1. Measure long-running behavioral variety on multiple seeded-from-empty worlds and across local models. Improve retrieval and exposure to prior unfinished projects using those results.
2. Add owner-facing memory and project history views with source-event links, along with artifact editing and a physical inventory view.
3. Extend the versioned world contract for a second resident or a separate renderer after profiling prompt size, scheduler behavior, and world contention.
