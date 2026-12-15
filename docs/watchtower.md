# WATCHTOWER

WATCHTOWER lets the owner use the same world from an approved phone. The Windows backend stays authoritative. Local Windows use continues through the existing shortcut. In Visitor mode, physical speech requires the visitor avatar to approach the inhabitant. Mailbox letters are persistent and can be sent without entering.

[Optional phone world controls](watchtower-world-controls.md) use a separate grant and stay reachable when the simulation stops.

## Live conversation

- Expand the transcript or resize its lower edge on desktop. On a narrow screen, **Expand conversation** opens it at full height. Use the visible **Send** control or Enter. Shift+Enter keeps a newline in the message.
- **I have to go** ends the current visit and returns to Observer. **Add farewell note** is optional. Reloads and lost connections simply let the visitor lease expire.
- Administrator mode can adjust the reply grace period. The default is 90 real seconds. A typing signal lasts up to six seconds. Neither holds the inhabitant in a conversation or blocks time.
- In **Mailbox**, a delivered letter is stored durably. A read receipt appears only if the recipient opens or acknowledges the letter. Optional notices appear while the mailbox is open, subject to quiet hours in the Windows host's local time.

## Prepare a private deployment

Keep the optional listener disabled until the owner approves a private route and device. Use a reverse proxy authorized for the private network. The configured name must be the exact HTTPS origin the phone will use. The proxy must retain the public-facing Host and Origin while forwarding only to the WATCHTOWER loopback port. The desktop and Ollama ports stay outside the proxy.

For an approved Tailscale deployment, restrict access to the intended phone and the chosen HTTPS port. HTTPS certificate issuance can expose the hostname through Certificate Transparency, so select an appropriate host name before enabling certificates. Use Serve inside the tailnet. Review the [Serve command](https://tailscale.com/docs/reference/tailscale-cli/serve) and [HTTPS naming guidance](https://tailscale.com/kb/1153/enabling-https).

1. With approval for the planned deployment and maintenance window, add the following settings in the installed application's private desktop configuration. The hostname below is an example.

   ```json
   {
     "watchtower_origin": "https://yggdrasil.example.ts.net:8443",
     "watchtower_port": 8777
   }
   ```

   Preserve the existing world, ports and model fields. The CLI equivalents are `--watchtower-origin` and `--watchtower-port`. The listener binds to `127.0.0.1`. Apply the settings at the next authorized backend restart.

2. Check for an existing Serve rule on the chosen port. Within the approved network setup, add the unused HTTPS route. This example forwards just the WATCHTOWER target.

   ```powershell
   tailscale serve --bg --https=8443 http://127.0.0.1:8777
   ```

3. Open **Administrator → WATCHTOWER devices** from the Windows app. Choose the intended permissions and create a code. Open the approved private HTTPS address on the phone. Submit the five-minute code and a device label.
4. Compare the confirmation on both screens, then approve that matching request on Windows. The phone can view the map. Archive, visitor controls and correspondence require separate grants.
5. To install the standalone view, use the browser's install or Home screen action. [Installability guidance](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable).

For removal, revoke the device in Administrator mode. For the example route above, remove it with `tailscale serve --bg --https=8443 http://127.0.0.1:8777 off` and check `tailscale serve status`. Remove the WATCHTOWER settings at the next authorized restart. Keep unrelated private network routes intact.

## Boundaries and current evidence

The private session uses Secure, HttpOnly, SameSite cookies and per-session CSRF validation. A private session cannot open administrative endpoints. Credentials and grants live next to the world in separate local storage and are excluded from transferable world backups. A world restore invalidates active device sessions.

The isolated HTTPS checks used Windows Chrome with a mobile viewport and touch emulation. A separate trial used a TLS frontend and the same plain HTTP WATCHTOWER listener used behind a private proxy. It verified exact Host and Origin handling, pairing, limited grants and revocation. [Proxy evidence](../evidence/v1/M10/watchtower-proxy.md). Physical Android and the approved private route require a separate device run. The app has no background push delivery. After disconnection, the installed view offers a reconnect screen and does not retain private world responses offline.
