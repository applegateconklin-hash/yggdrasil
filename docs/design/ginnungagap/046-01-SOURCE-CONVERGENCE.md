# 046-01 source convergence

Owner approval: first isolated engineering assignment only. No deployment, installed-service change, model inference, dependency installation, or permanent-world activation is part of this work.

## Source authority and integration matrix

| Capability | Exact source | Integration decision |
|---|---|---|
| Integrated World Laboratory, startup profiles, journal policy, accurate reading events, portable correspondence | `477960443ced51922259124eaae184e2c0b0b432` | Branch base. Retain its backend, schema, policy engines, standalone Test Lab and complete library assets. Its ancestry includes `b016c8007ad5c617c8fce02c6da2902c9f0c4a8e` and `e9846460e37187408955fdf86c3dc4868b38fed1`. |
| Midgard workspace | `255524b925865ce7e1741e6bf045ca65012a4665` | Port UI changes since `6d7b7ca`; do not substitute donor backend files. |
| Journal timestamps | `eaf87eff7ab7fcc1a8e019a6a03180b4a41d42cc` | Preserve authoritative event timestamps and explicit timezone labels. |
| Standalone Test Lab entry | `4845d18e2e9082731d591600401208baaff4624d` | Local Administrator gets the desktop link **and retains embedded controls**. Private clients retain their existing lab grant path; no phone link to its own loopback host. |
| Android client and independently hosted lifecycle controller | `93cd6d1edc93553c2abe955cdcefb71c76ce7e81` | Port Android source, controller, control page and receipt tests. Apply additive desktop/server/DeviceAccess changes since common source `d6df2b787a1022e51ffbafed7a99d82adbbe5ae4`. |

The UI and integrated backend share merge base `72480d54c297d19d0e32cfbf426b05c4180c271c`; neither donor tip is a replacement for the integrated application. This is a patch integration, not a claim that the entire donor history was merged. The 100-book manifest and text bundle remain byte-identical to the integrated base. No schema migration is introduced.

## Resolved compatibility differences

- Keep Matthew's display name; retain historical internal mailbox actor IDs and existing mail data semantics.
- Keep World Manager's newer startup/profile/policy controls. The donor's obsolete `timestamp` helper was not substituted for the newer profile `select` helper.
- Keep both local Test Lab entry and embedded grant-scoped functionality. No Test Lab execution engine or GPU policy files were changed.
- Add the optional controller link, `watchtower_control_port`, separate control session policy, and `world_runtime` readiness field. Disabled unless configured; no installation configuration is written.
- Add `world_id` to simulation snapshots for the current-world heading. `world_runtime` remains an ephemeral instance guard; it is not a saved-world identity.
- Reading feed uses `display` when supplied by 044, preserving original summary and export records. Grouping does not combine different passage presentations.
- Clear feed data when the viewing scope changes. Do not remount unchanged feed entries, lose open groups, or substitute a failed diagnostic request with a claim that recording is disabled.
- Android History navigates the new activity feed; older hosts retain their tab adapter. World navigation returns to the workspace and resident inspector. Origin restrictions, TLS rejection, package ID and bounded CSV/JSONL sharing remain unchanged.
- Unknown direct lifecycle operations reject before a receipt is created. Receipt replay, disconnected recovery and ordinary-pairing exclusion retain the donor semantics.

## Intentional current limitations

This is not universal WATCHTOWER management. Remote owner administration, cross-world grant enrollment, durable installation identity/lineage epochs, multiple simultaneous resident runtimes, resident computers, notifications and sandbox execution remain later phases. The independent helper controls the selected initialized deployment; it cannot bootstrap an empty registry. Ordinary pairing cannot promote itself into management authority.

The existing `fresh` lifecycle operation creates, selects and starts a distinct world, archiving the prior selection. It differs from create-only. This integration does not change that behavior or add profile selection to the phone's fresh form. On the Windows host, World Manager still exposes reviewed startup profiles.

The standalone link uses the existing default local Test Lab port 18765. A custom-port installation must use its configured shortcut/address. Opening the entry does not start/stop a service or change the resident selection. Resource clearance remains enforced by the existing Test Lab implementation.

## Qualification and rollback

See [046-01 contract v1](046-01-CONTRACT-V1.md) and the qualification report in `docs/qualification/YGG-046-01.md`. Functional fixtures and mock UI runs are not behavioral evidence. Android compile-only output is deliberately unsigned; no production signing key is read. Physical Android, private HTTPS transport, responsive phone acceptance and installed acceptance are separate gates.

There is no production rollback to perform: nothing is deployed. Discarding this candidate branch/worktree leaves the installed application unchanged. A future deployment must use the established preservation and release-switch procedure, preserve current grants and world data, and have separate owner authorization. Never recover by copying old donor databases or overwriting the integrated backend with donor files.
