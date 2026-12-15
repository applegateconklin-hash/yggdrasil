# WATCHTOWER world controls

Pair a phone separately for the **World controls** page. A paired phone can start the selected world,
stop it gracefully, or start a fresh world with a chosen label. Fresh awakening creates and selects
a distinct world and archives the previous selection in Windows World Manager. The previous
inhabitant and its history remain available there. The ordinary Observer and Visitor grants carry
no lifecycle permission.

## Activate on Windows

Use the [release procedure](program/V1-FOUNDATIONS/PRESERVATION.md) during an authorized maintenance window.
In the staged Windows installation, retain the existing `watchtower_origin`, `watchtower_port`, world
selection and `world_id`. Add an unused loopback port such as `"watchtower_control_port": 8778` to the
private `data/desktop.json`. The portal stays disabled when this setting is absent. The Windows shortcut
starts the controller in the background. For a headless rollout, start it explicitly from the selected
installation with `python -m yggdrasil.host_control start-helper`.

Add the control path to the existing private HTTPS listener, keeping the primary WATCHTOWER route on
`/`. The example uses HTTPS port 8443 and control loopback port 8778. Use the configured ports and
verify the status still shows both routes and no Funnel. [Tailscale Serve configuration](https://tailscale.com/docs/reference/tailscale-cli/serve)

```powershell
tailscale serve --bg --https=8443 --set-path=/world-controls http://127.0.0.1:8778
tailscale serve status
```

On the Windows host, run `python -m yggdrasil.host_control challenge` from the installed release.
On the phone, open **World controls** in WATCHTOWER and enter the code. Verify the phone's confirmation
against `python -m yggdrasil.host_control status`, then approve that matching request with
`python -m yggdrasil.host_control approve --device <request-id>`. The five-minute code is single-use.
Control sessions expire after seven days idle or 30 days total and can be revoked immediately on Windows
with `python -m yggdrasil.host_control revoke --device <device-id>`.

Bookmark the private `/world-controls/` page on the phone. It remains reachable while the simulation is
stopped, provided the Windows PC, Tailscale, and the controller are still running. After a Windows reboot,
open the desktop shortcut once or start the helper headlessly. Fresh awakening preserves the prior world,
and Windows **World Manager** can select it again.

Remove only the control path with `tailscale serve --bg --https=8443 --set-path=/world-controls off`.
Revoke control devices on Windows and remove the optional configuration at the next authorized release
switch. Retain the selected world and matching runtime during rollback.
