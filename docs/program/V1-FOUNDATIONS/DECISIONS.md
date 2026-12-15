# Decisions, dependencies and boundaries

## Authority register

| Decision | Standing authority or proposed handling |
| --- | --- |
| Existing owner direction | Preserve Vesper and the inhabited world. Keep Windows one-click launch, local Ollama, default `qwen3.8:27b`, optional compatible installed alternatives, 2D presentation, one resident, original assets and both approved maps. Use the existing Git origin. |
| Approval required now | Rigr approves the V1 plan and activates Goal mode. Until both occur, only planning, reference incorporation and baseline inspection apply. |
| Delegated after approval | Routine code, tests, assets, project-local tooling, isolated migration rehearsals, sanitized evidence and publication of qualified milestones. Prefer background work. Keep any visible desktop use brief and announced. |
| Separate maintenance authority | Confirm a window before stopping, restarting, migrating, activating or overwriting the owner world. Preserve the launcher and running checkout. If the existing world holds the inference lease, continue independent checks. Coordinate an available inference window without competing for the GPU. |
| Separate network and device authority | Before private access is enabled, obtain owner approval for the chosen network, any install, account enrollment, access policy and HTTPS naming implications. Pair the authorized phone and coordinate actual device testing. Do not expose services first. |
| Private deployment | The owner selected an approximate weather reference. Keep the location in local settings only. Verify permitted provider use and disclose the outbound data before enabling that deployment. Use a public test location for disposable evidence. |
| Excluded | New models, paid inference, third-party network installation without approval, router changes, public tunnels, public Ollama, startup tasks, host configuration changes, private uploads and additional autonomous inhabitants. |

## Dependency assessment

- **Keep Python and SQLite.** The [current launcher requirements](../../../README.md) start at Python 3.11 with SQLite JSON. Planning verified Python 3.12.10, SQLite 3.49.1, JSON and FTS5 in memory. Use FTS5 as a rebuildable search index and feature-check it before migration. Support a bounded indexed token lookup where unavailable. Keep canonical authored content outside search indexes.
- **Clock compatibility.** The desktop interpreter resolved the relevant IANA zone. The existing test virtual environment reported zero zones. Check each interpreter separately. Use standard-library zoneinfo with project-local timezone data if needed, pin and document any addition. Fail clearly on missing zone data. Never substitute fixed offsets across DST.
- **Browser and tests.** Retain Canvas, vanilla JavaScript and existing local Chrome. Playwright 1.66.0 and Pillow 13.0.0 are present in the project test environment. Keep them out of the runtime. Use an app manifest, appropriate icons, responsive navigation and HTTPS for Android installation, with a normal responsive browser view available. Only static, versioned assets may be cached offline. See [MDN installability guidance](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable).
- **Local generation.** Preserve installed-tag, local-weight and remote-manifest checks, loopback requests, constrained proposals and cancellation. Existing Genesis evidence covers Qwen and GPT-OSS 20B. GPT-OSS 120B generation remains unqualified. No claim about current model residency. Add a shared per-user endpoint lease and respect the old checkout’s existing lease during transition. A new worktree’s lock directory alone cannot protect the installed instance.
- **External weather.** Candidate [Open-Meteo forecast API](https://open-meteo.com/en/docs) provides model-based conditions. Label the source accurately. Its [terms and privacy notice](https://open-meteo.com/en/terms) restrict free service to noncommercial use and require attribution under CC BY 4.0. Recheck eligibility, limits, attribution and licensing before enabling. Do not infer eligibility from the project name. Keep provider substitution behind a fixed interface. No automatic paid subscription or alternative data source.

## Proposed privilege model

The current local API trusts processes on the owner’s machine. V1 will keep local OS trust for owner bootstrap and enforce a narrower session on every data request. Use separate local and remote route tables. Remote traffic must never inherit local authority via a loopback proxy.

| Active grant | Permitted | Withheld |
| --- | --- | --- |
| Unpaired remote | Minimal pairing screen and rate-limited pairing submission | World, profile, diagnostics and all controls |
| Owner observer | World and read-only archive via explicit observer privileges | In-world presence, editing, send, mark read and administration |
| Owner correspondence | Explicit mailbox operations including send and acknowledge | Physical visitor entry or administrative changes |
| Visitor | Explicit entry, motion, speech, permitted interactions and shared works | Private archive, owner mailbox, unshared metadata, settings and controls |
| Owner stewardship | Validated library additions, gifts, notes, placement, proposal review | Editing resident-authored material and arbitrary host actions |
| Local administrator | Health, model, schedules, pause, step, resume, backup, restore, device control, shutdown | Remote administration and editing resident-authored records |

Paired owner devices may hold multiple approved capabilities. Changing perspective must mint or narrow the active scope server-side, clear incompatible client state and reject stale responses. An ordinary visitor cannot elevate through query parameters, alternate endpoints or client-side mode changes. Never include private titles, IDs, event details or activity labels in visitor summaries. Only one controller moves the embodied visitor at once. Expire abandoned control and handle takeover explicitly. Observation alone never takes over.

### Pairing design

1. Default to loopback only with remote routing disabled. Candidate [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) can forward private HTTPS to a dedicated restricted loopback listener. Never proxy the existing desktop port or Ollama. Restrict network policy to the approved device and service. Publicly trusted HTTPS can disclose machine and network names in certificate transparency logs. Review [naming implications](https://tailscale.com/docs/how-to/set-up-https-certificates) before enabling or choose another owner-approved private approach.
2. A local administrator creates a short-lived, single-use random challenge and chooses allowed scopes. Submit the challenge in a protected request body, confirm the matching device locally, expire after five minutes and limit attempts. No secrets in URLs, source, analytics, screenshots or logs. Deny replay. Private network membership and forwarding headers alone confer no session.
3. Use opaque random remote session credentials, hashed server-side, scoped to device, world and privileges. Use host-only Secure, HttpOnly, SameSite=Strict cookies over HTTPS, exact origin and host checks, CSRF protection on mutations, bounded requests and rate limits. Rotate on grant changes, enforce idle and absolute expiry, and support immediate local revocation. Keep device state outside restorable world snapshots and invalidate sessions on restore. See [OWASP session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).
4. Test negative authorization locally before enabling any remote traffic. Verify actual private Android connection, restricted scopes, expiration, revocation and disablement. Document removal of the specific private route without disrupting other services.

## Internet Archive authority

The owner approved anonymous, read-only access to official Internet Archive endpoints. Use validated HTTPS host and path pairs, check redirect destinations and bind connections to vetted public addresses. Accept only positive rights evidence and non-restricted files. Automated requests identify YGGDRASIL, its version and the requesting model. Limit request rate, concurrency, cache, text size and bandwidth, and respect Retry-After. Private memories, configuration content and journal text are never used as outbound search terms. The owner controls activation, deactivation and resource limits separately from installed-world maintenance. See [Internet Archive's automation guidance](https://archive.org/developers/bots.html) and [item metadata API](https://archive.org/developers/md-read.html).

## Data and capability rules

- Treat model proposals, artifacts, messages, books, knowledge results and weather as untrusted typed data. Escape rendering, bound sizes and validate IDs, finite coordinates, proximity, evidence visibility, ownership, resource balances and allowed verbs on the server. No resident action can cause arbitrary requests, host file operations, execution, installation, credentials access, changes to safety controls or replication.
- Retain failures as concise categorized diagnostics. Store observable outcomes, numeric metrics and voluntary authored text. Discard reasoning fields. Never log prompts, raw model output, private correspondence or credentials. Scope rotating logs and restrict database paths and snapshot identifiers.
- Use one allowlisted HTTPS forecast host and path with TLS verification, no redirects, fixed fields and bounded response time and size. Send only required weather parameters and approximate coordinates. Provider sees the requesting network address. No messages, identity, host paths or world data. Cache the last valid sample privately, refresh near 15 minutes and back off on errors. Start with a two-refresh freshness limit and mark expired forecasts unavailable. Report missing fields as unknown. Keep independent and manual modes network-free.
- Keep notices foreground-only initially. No push subscription or external messaging account. Require separate review for future closed-browser delivery. The host and backend must remain running for remote interaction.

## Foundry Mobile Materials Amendment 003

The owner authorized a shared desktop and mobile material delivery capability for V1. The paired mobile grant is separate from other Administrator privileges. Development and isolated testing use disposable worlds and keep private connectivity disabled. The amendment grants no production inventory change by itself, remote-world administration, or authority to implement the V2 backlog. [Published amendment](../../design/FOUNDRY-MOBILE-MATERIALS-AMENDMENT-003.md), source commit e6c45a0d1007b0b5c6f7ae9ef137df15eb21d1db.
