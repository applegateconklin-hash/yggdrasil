# M10 exact-candidate native Windows desktop

The tested candidate was `f0b8e1e56d1c38dd69949bac5db5de380af55749`. Windows resolved the disposable shortcut and the harness launched its exact executable, arguments and working directory on a separate non-input desktop. The native launcher opened installed Chrome in app mode. The desktop used by the owner stayed selected. The renderer screenshots came from the verified app windows. [Windows process desktop reference](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/ns-processthreadsapi-startupinfow).

- The window resized to 1220 by 940 and maximized, minimized and restored. [Resized app window](native-isolated-resized.png).
- Closing Chrome left the disposable simulation making decisions. Reopening connected to the same backend process.
- World Manager selected a second disposable world. After a clean stop and relaunch, a different backend reopened that world and its same resident. The qualifier reproduced the occupied-port diagnostic and stopped the disposable backend. [Selected world after relaunch](native-isolated-selected-world.png).

The test used deterministic cognition on a separate loopback endpoint. It left the production shortcut and installed Genesis process outside the fixture. Two preflight harness attempts stopped before completing. The final run verified each window by enumerating the disposable desktop directly. [Qualification record](native-isolated-desktop.json).
