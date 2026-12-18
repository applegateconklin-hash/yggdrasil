# WATCHTOWER Standalone Test Lab 037

## Disposition

**BLOCKED for full GUI acceptance.** The standalone backend and shortcut installer were exercised locally, and the automated CPU suite passed. The embedded browser used for this qualification displayed the standalone shell but not the Test Lab panel. Source inspection identified and corrected a duplicated `/api/test-lab/` route prefix. RIGR directed Codex to stop browser workarounds and return the candidate for owner-assisted GUI verification. No real-model or GPU experiment was run.

## Implementation

- Added `--test-lab-only`, which starts the dedicated local Test Lab service without constructing the resident simulation, world manager, or Ollama endpoint lease.
- Added a standalone responsive page, adapter, and styles. It uses the shared Test Lab component and API, while exposing local cleanup and shutdown controls.
- Added Windows launcher and shortcut repair scripts. The launcher uses readiness detection, reconnects to the existing service, starts a hidden backend when needed, waits for readiness, and reports startup failures in a Windows message box. A bounded readiness retry handles the brief port-bound/startup interval.
- Added individually confirmed deletion and separately confirmed bulk cleanup for terminal runs. Deletion refuses active workers, validates the run tree against canonical escape and reparse points, preserves runs referenced by saved experiment configurations or other runs, removes receipts and history transactionally, and confines permanent file removal to the Test Lab run root.
- Shutdown rejects both an in-process worker and a cross-process worker lease. Browser closure leaves the independent backend and worker running.
- Retained GPU resource guards. Refusal diagnostics now include utilization, VRAM measurements and competing process identity where telemetry is available. The standalone page avoids the resident UI's continuous world-canvas animation loop.

## Verification

- Focused Test Lab and GPU-guard tests: **38 passed, 1 skipped**. The skip is the real symlink creation check; this Windows account cannot create a symlink. Path-boundary checks, saved-fixture dependencies, active-worker protection, deletion boundaries, production-file non-mutation, standalone routing and shutdown lease protection passed.
- Full repository suite: **234 passed, 1 skipped in 136.713 seconds**.
- `compileall`, Node syntax checks for both Test Lab scripts, and `git diff --check`: passed.
- Local launcher/backend: launched against the dedicated Test Lab data path; `/api/test-lab/ready` reported standalone mode and the root served the standalone HTML without `app.js` or a resident-world canvas. Authenticated local `capabilities`, `configs`, and `runs` endpoints responded successfully. The disposable backend was shut down through its authenticated local control.
- Desktop shortcut installer: created and read back `C:\Users\d1g1t\OneDrive\Desktop\YGGDRASIL Test Lab.lnk`, targeting this candidate worktree's `Launch-Test-Lab.cmd` and project icon. The shortcut target exists. Direct activation of the `.lnk` was blocked by Windows process-launch policy; no workaround was attempted.
- Standalone browser: the observed page showed its shell but left the experiment panel blank. Diagnosis found the shared component passed `test-lab/...` paths while the adapter prepended `/api/test-lab/`, generating invalid `/api/test-lab/test-lab/...` requests. The adapter was corrected to use `/api/${path}`, and focused automated coverage now protects that route contract. A post-fix GUI mock comparison and export were not verified.
- The separate PowerShell mock-run attempt omitted the required `Origin` header and was rejected by the loopback guard before configuration or run creation. No mock run was created. The failure was retained and not retried after coordinator direction.
- No real Ollama generation, GPU inference, production activation, resident-world migration, or resident-world modification occurred.

## Operator launch

Run `Install-Test-Lab-Shortcut.cmd` from the candidate project folder to create or repair the desktop shortcut. Then launch **YGGDRASIL Test Lab** or run `Launch-Test-Lab.cmd`. The standalone service uses `127.0.0.1:18765`; data and diagnostic logs are under `%LOCALAPPDATA%\YGGDRASIL\TestLab\`. Closing the browser leaves the backend running. To stop it, cancel and wait for all workers to finish, then use **Stop Test Lab backend** in the local Test Lab page.

Before using this candidate for an experiment, open the desktop shortcut in the owner's installed Chrome and verify that the configuration/history panel renders. Run a small disposable mock comparison, export its report and action CSV, and verify individual deletion from the history list. Do not authorize GPU work until the ordinary owner resource-clearance process passes.

## Known limitations

- Post-fix rendering, GUI-started mock comparison/export, direct `.lnk` activation, and GUI deletion confirmation remain unverified.
- The available browser automation did not expose a usable native Chrome target, and the in-app browser restrictions prevented supported post-fix visual qualification. The Python Playwright package is not installed in the selected environment; no dependency was installed.
- Process termination recovery is not claimed. An interrupted worker is marked interrupted and its partial evidence is retained; decision-level resume/replay is not implemented.
- This is a development branch candidate; the installed resident-world release was not changed.
