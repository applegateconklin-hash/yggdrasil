# M10 native Windows startup diagnostics

Tested the V1 launcher from clean revision `8d4ef094d30888d0aedc5015df4743a158016c33`. The application runtime, web assets and desktop entry point match candidate `2afd8f513294b37966721dec6cb6356b8d4d6f65`. The earlier [native shortcut report](release-native-shortcut.json) covers the successful dedicated Chrome launch and same-process reconnect.

The seven checks ran with real Windows dialog windows on a temporary desktop that never became the input desktop. The harness verified each window's launcher process, read the dialog and compared it to the saved launcher log. It used new loopback endpoints and disposable databases. The Chrome absence case injected an empty detection result on a machine with Chrome installed. The two Ollama warning cases recorded the verified Chrome handoff without opening extra browser windows. [Windows desktop API](https://learn.microsoft.com/en-us/windows/win32/winstation/window-station-and-desktop-functions).

| Condition | Dialog and outcome | Time to dialog |
| --- | --- | ---: |
| Malformed configuration | Startup failed. The dialog identifies the unreadable desktop configuration. | 0.45 s |
| Corrupt database | Startup failed. The backend reported an invalid SQLite database and preserved its bytes. | 3.16 s |
| Missing database | Startup failed. The launcher directs the owner to restore or explicitly initialize. | 0.91 s |
| Port occupied by an unrelated service | Startup failed. The launcher reports the conflict. | 0.31 s |
| Chrome detection returns no installation | Startup failed. The launcher offers the default-browser command. | 0.30 s |
| Unavailable Ollama service | Ollama unavailable. Acknowledgment lets the verified world proceed to Chrome handoff. The backend exits cleanly through Administrator shutdown. | 3.02 s |
| Ollama inventory lacks the configured model | Configured model unavailable. Acknowledgment lets the verified world proceed to Chrome handoff. The backend exits cleanly through Administrator shutdown. | 1.52 s |

Each fatal case returned exit status 1 and preserved the corresponding fixture database or its absence. Each warning case returned exit status 0 and kept a usable paused world until shutdown. Every visible diagnostic appeared in its launcher log. The installed Genesis process continued serving Vesper throughout. [Verification report](startup-diagnostics.json), [native model warning](startup-model-warning.png).
