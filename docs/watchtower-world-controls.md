# WATCHTOWER world controls

Pair a phone separately for the **World controls** page. A paired phone can start the selected world,
stop it gracefully, or start a fresh world with a chosen label. Fresh awakening creates and selects
a distinct world and archives the previous selection in Windows World Manager. The previous
inhabitant and its history remain available there. The ordinary Observer and Visitor grants carry
no lifecycle permission.

Lifecycle commands have a per-device request identifier and a durable receipt. If the phone disconnects
after submitting one, **Check last request** reads that receipt. An unconfirmed result calls for checking
the displayed world state before initiating a new request. A replay with the original identifier returns
the completed result without performing the action again. Delayed commands cannot target a different
running instance, even if it is the same saved world. Simultaneous requests receive a busy response.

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
Revoke control devices on Windows and use `python -m yggdrasil.host_control stop-helper` to stop the
controller independently. It waits for a free operation lock and reports a busy result while a lifecycle
command is active. Remove the optional configuration as part of the authorized release switch.

## Production verification and recovery

1. Retain the staged archive, qualified commit and existing Serve status. Identify the real desktop shortcut,
   selected world and installation paths. Preserve the old runtime, configuration, World Manager registry,
   protected backups and existing WATCHTOWER phone grants. Do not edit the running installation in place.
2. With an approved maintenance window, stop the verified source gracefully and take a fresh consistent
   private backup. Stage the existing worlds and registry in the candidate. Verify stable identities and
   application data. Use the existing release-switch journal to select the versioned candidate.
3. Before resuming autonomy, verify the deployment, both promised loopback listeners, the unchanged root
   WATCHTOWER route and the new controls route. Pair the intended phone separately and confirm its receipt
   and permissions. Do not perform fresh awakening on the production world as a qualification exercise.
4. If activation fails, remove just the controls mount, stop the new helper with its operator command, and
   check that ordinary WATCHTOWER is available. Follow the release-switch journal for runtime rollback if
   needed. Keep any newer world records and reconcile with the owner before selecting an older copy.

### Read-only rehearsal before a maintenance window

From the qualification checkout, stage the verified runtime archive into a new private directory.

```powershell
python -m tools.watchtower_stage --bundle <runtime-archive.tar> --sha256 <verified-SHA-256> --output <new-private-directory>
```

The rehearsal copies the live catalog, registered worlds, checkpoints and existing WATCHTOWER phone
grants using verified SQLite snapshots. It checks the original world and launcher before and after the
copy. The rehearsal shortcut and its copies stay private. They may become stale as soon as Vesper
acts or a phone session changes. At cutover, pause and drain activity, take fresh verified copies
under the [release procedure](program/V1-FOUNDATIONS/PRESERVATION.md), and keep the original runtime
and launcher recovery journal. Verify the ordinary phone route with the already paired phone before
adding or pairing the separate lifecycle route. Verify the controller port is free before activation.
Use the same command with `--stopped-source` for a fresh cutover copy after the approved pause,
Archive drain, graceful shutdown, and verified private backup. It holds the source leases and
loopback ports offline while checking the paused resident state and copying the complete catalog.
Submit the resulting `Staged release.lnk` to the release-switch journal. Staging leaves the installed
shortcut and Serve paths untouched.
