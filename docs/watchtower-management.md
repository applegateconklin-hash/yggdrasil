# Independent WATCHTOWER management (046-02 candidate)

This candidate is not installed. Use a disposable configuration for engineering. Deployment, enrolling Matthew's real phone, and adding a private proxy route require a separately authorized release operation. Closing this web page does not stop a world. Stopping the management service does not stop a world either.

## Service and registration

From this candidate checkout, with existing Python dependencies available:

```powershell
python -m yggdrasil.management serve --config <desktop-config.json> --root <private-management-directory> --port 8780
```

The configuration uses the existing desktop schema, including the base world path, optional expected world ID, runtime port, Ollama port and approved `watchtower_origin`. A World Manager registry must already exist, including an explicitly initialized empty registry. The service never awakens or registers an unlisted database automatically. It reads the existing catalog and verified registered paths; its private root contains installation identity, device grants, operator key, review cursors and operation receipts, never a copy of resident lives.

The listener binds only to `127.0.0.1`. A future authorized installation should proxy the same private Tailscale HTTPS origin's `/watchtower/` mount to this listener; either preserved or stripped mount paths are supported. Keep the existing Midgard `/` and lifecycle `/world-controls/` routes. Do not enable public Funnel, router port forwarding, or wildcard origins. TLS must remain valid; no certificate bypass is implemented. This assignment tests isolated loopback transport and origin headers, not the owner's private route.

## Pairing and separate permissions

Use the same explicit configuration, root and port for operator commands:

```powershell
python -m yggdrasil.management challenge --config <desktop-config.json> --root <private-management-directory> --port 8780 --roles observe mail control
python -m yggdrasil.management status --config <desktop-config.json> --root <private-management-directory> --port 8780
python -m yggdrasil.management approve --config <desktop-config.json> --root <private-management-directory> --port 8780 --device <pending-id>
python -m yggdrasil.management revoke --config <desktop-config.json> --root <private-management-directory> --port 8780 --device <enrolled-id>
```

Enter the expiring code in the phone's management page. Compare the phone's confirmation text with host status before approving that exact pending ID. Default challenge permission is observation only. `observe` permits private resident observation/digests; `mail` permits mailbox access and guarded correspondence; `control` permits lifecycle and host diagnostics. None automatically grants another. Each grant covers this registered installation, not arbitrary host files. Existing ordinary WATCHTOWER and independent-control grants/cookies are unchanged and cannot authorize this new service. Revocation invalidates the device immediately on the next request.

The Android candidate adds **Manage**, opening `/watchtower/` on its configured HTTPS origin. World/Talk/History/Controls remain available. No address, credentials or signing secret is embedded. The standalone management web page is also usable in a phone browser.

## Use

- **Overview:** registered worlds, resident identity/location, latest accepted decision, timestamped lifecycle states. Health refreshes without replacing open records or stealing focus. Samples older than ten seconds are marked stale.
- **Worlds:** resident observation, saved/current activity distinction, reading passages, journals, objects, discovered Archive works, reading notes and authored intentions. Event presentation is derived; historical records remain unchanged.
- **Activity:** since the last explicit review, last hour/four hours/twelve hours (labeled Overnight)/24 hours. Counts link to committed source events. Unknown timezone stamps do not enter time-window counts. World time and wall-clock time are labeled separately. Mark reviewed advances Matthew's persistent world-specific cursor; polling does not.
- **Inbox:** world-scoped letters and reply target, category, composer and older-message paging. Existing portable/home/disabled policies are preserved. Reading stored letters works while a world is stopped. Sending or marking read currently requires that world's runtime online; the service does not open a second world writer for offline mailbox writes.
- **Administration:** explicit start, stop, pause, resume and restart. Stop/restart require in-page confirmation. Another running world is never stopped implicitly; concurrent world workers belong to 046-03. Resources show measured host CPU/RAM and runtime diagnostics; GPU diagnostics are reported unavailable rather than loading a model.

## Interrupted operations and failures

The browser saves an operation's request ID before sending it. Reconnect and use **Recover result**. A completed receipt is authoritative; an unknown receipt permits resending the same request ID, never inventing a replacement. An unconfirmed receipt means the host may have applied the command before interruption: inspect runtime and host logs; the service refuses replay. Do not clear local browser storage to retry an uncertain mutation.

Start/restart use existing launcher and World Manager protections. Pause/resume/mail validate world and runtime together within the simulation lock. A failed health probe is unknown/disconnected, not stopped. Resident-selected idle/rest actions and elapsed activity durations are waiting states, not runtime failures. No psychological interpretation or model-generated digest is performed.

To stop management only:

```powershell
python -m yggdrasil.management stop-service --config <desktop-config.json> --root <private-management-directory> --port 8780
```

Shutdown refuses during an active operation. Preserve the private root across service restarts: it retains grants, receipts and review cursors. Do not delete/regenerate keys as a recovery shortcut. A future rollback stops only this new service and removes its new private proxy mount; original Midgard, World Manager and Test Lab interfaces remain unchanged. Do not restore resident databases to roll back this UI.

## Qualification boundaries

Use `python -m tools.management_fixture <new-evidence-directory>` for a bounded one-hour fixture. It creates temporary worlds and MockProvider runtimes, a real loopback Midgard backend, separate management and Test Lab services. Its local-browser transport substitution is test-only and does not qualify HTTPS or a physical phone. Write its documented `stop` sentinel for graceful cleanup. Never point that fixture at existing worlds.

Physical Galaxy S24 Ultra acceptance, production installation, private-route configuration, real-model/GPU activity and 046-03 concurrency are outside this assignment. An unsigned compile-check APK is not an installable release; production upgrades must use the retained project signing key and a separately reviewed version promotion.
