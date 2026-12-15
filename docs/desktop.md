# Windows desktop launcher

Run `Install-Yggdrasil-Shortcut.cmd` from the project folder to install or repair **YGGDRASIL** on your Desktop. The installer uses Windows’ Desktop known folder, including redirection to OneDrive, and writes a per-user shortcut with the project icon. Rerun the installer after moving the checkout. An unrelated shortcut with the same name is reported before any replacement.

Double-click **YGGDRASIL** to open the world. The shortcut uses Windows’ windowless Python executable. It starts a detached backend only when the expected world is offline. The existing simulation keeps running when the Chrome window closes. Open the shortcut again to reconnect. Use **Administrator → Stop simulation** to save the world and exit the backend. Startup is driven by the shortcut.

Chrome application mode uses the project-owned profile in `data\desktop\chrome-profile`. It opens a dedicated resizable window with normal Windows caption controls. If Chrome is unavailable, the launcher explains the failure. The Genesis `Launch-Yggdrasil.cmd` remains available for the default browser or console troubleshooting. [Chromium application switch](https://github.com/chromium/chromium/blob/main/chrome/common/chrome_switches.h).

If Ollama already answers on its configured loopback port, the launcher uses it. Otherwise it can start the installed `ollama serve` executable in the background. The child receives loopback and cloud-disabled settings in its own process environment. The launcher checks the world’s saved model against the live local inventory and verifies a local weight manifest. Model installation remains a separate owner action. [Ollama on Windows](https://docs.ollama.com/windows), [Ollama local-only settings](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features).

## Settings and diagnostics

The desktop defaults match Genesis. The backend uses port 8765, Ollama uses port 11434, and the world is `data\world.sqlite3`. To override a default, create `data\desktop.json` with the relevant entries. Relative paths resolve from the project folder. This example changes the app port while keeping the same world.

```json
{
  "port": 8767
}
```

The local launch keys are `port`, `ollama_port`, `world`, `start_ollama` and optional `world_id`. The standard Ollama port enables startup by default. On another Ollama port, start the endpoint yourself or explicitly set `start_ollama` to `true`. A separate base world path gets its own browser profile and backend logs. Use **Administrator → World Manager** to select worlds within the current installation. Stop the backend before changing its ports or base database path. Optional `watchtower_origin` and `watchtower_port` configure the separately approved private listener. [WATCHTOWER setup](watchtower.md).

| Result | What to do |
| --- | --- |
| Ollama unavailable | Read the warning, then open the world or start the installed Ollama app. **Administrator** shows the endpoint status. |
| Configured model unavailable | Select an available local model under **Administrator**. Install other models separately if needed. |
| Port conflict | Close the older backend or application, or change `port` in `data\desktop.json`. |
| Backend, database or configuration error | Read the dialog and the latest relevant log. Repair the settings or restore a known world snapshot before retrying. |
| Chrome unavailable | Locate or install Google Chrome, or use the Genesis CMD launcher with your default browser. |
| Existing simulation | The app window reopens on the verified backend. The launcher log records the reused process ID. |

The default logs are `data\desktop\launcher.log`, `data\desktop\backend.log`, `data\desktop\ollama.log` if the launcher started Ollama, and `data\desktop\chrome.log`. Administrator events continue to be stored in the world database. Stopping the simulation leaves Ollama available for the next launch. An open Chrome window shows the stopped state until it closes or reloads.


## V1 development branch

V1 requires an existing schema-compatible database for the shortcut. If setting up a clean, deliberately new world, run the following once from the installation directory. A valid existing world is never replaced by initialization.

```powershell
python -m yggdrasil --initialize-world
```

On an existing Genesis world, follow the [preservation procedure](program/V1-FOUNDATIONS/PRESERVATION.md). The V1 backend refuses an unconverted schema. Set optional `world_id` alongside the staged database path to pin the verified world. The value is found in the private migration manifest. Keep both items in the local desktop configuration.
