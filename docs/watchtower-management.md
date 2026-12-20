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
python -m yggdrasil.management challenge --config <desktop-config.json> --root <private-management-directory> --port 8780 --roles observe mail control lab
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

## Resource governance and mobile Test Lab (046-04 candidate)

The authenticated **Resources** view reports host CPU/RAM, YGGDRASIL reservations, configured limits, worker identities where readable, pressure, inference queue length and per-world priority. The default admission policy permits three workers, reserves 1 GiB per worker against a 16 GiB aggregate world budget, and requires 16 GiB of available host RAM before admitting another worker. The broker keeps one active inference request and a bounded queue; an oldest-request turn after three higher-priority admissions prevents starvation. World-worker reservations are owned by PID plus process creation time and are reconciled after process or management restart. Aggregate RSS is monitored alongside reservations; neither setting controls unrelated Windows applications or external Ollama clients. If process identity, memory telemetry, or a live reservation is ambiguous, starts fail closed.

The remote **Test Lab** route is available to a separate `lab` grant. It operates only in the installation's `.test-lab` directory and distinct disposable index. Paired devices can save and start mock or CPU configurations, check readiness, monitor progress, pause/resume/cancel, export available evidence, and delete eligible terminal runs. CPU runs use the host's installed local Ollama model and still pass host resource admission; GPU configuration and starts remain local-owner-only. No model is downloaded. A run's persisted owner PID/create-time lease is required for remote control. The `lab` grant does not carry the host operator key; `control` alone cannot open Test Lab. Deletion refuses while a process, lease or saved-fixture dependency remains.

Activity review can aggregate registered worlds or show one selected world. It supports the existing fixed windows and custom local-time inputs (the browser converts the selected local offset to explicit ISO timestamps before submission). All-world source links open the attributed world and original event. Review positions advance only on the explicit review action; the all-world review submits per-world high-water marks. No event records are rewritten.

Notification categories are privately persisted with per-world enabled, priority, quiet-hours and private-text preferences, deduplicated source records, and unread/read state. New committed events and observed runtime transitions are ingested on authenticated overview/notification reads; this is polling-based, not an always-on monitor. Quiet-hours/priority preferences are recorded but cannot defer an external delivery because no push transport exists. Internal notifications remain visible. Android background push requires a separately approved delivery service/transport and is not qualified here.

The 1.0.4 source compiled and an APK signature was verified for an emulator-debug artifact using the standard Android debug key. That artifact is **not** signed with the retained WATCHTOWER release identity and is not upgrade-compatible. The retained release-key file/password were not present in the authorized workspace, so no release APK can be claimed. Do not install or distribute the debug APK as an owner release. No phone installation, Tailscale route activation, or physical-device acceptance was performed.
