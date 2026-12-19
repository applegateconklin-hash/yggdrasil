# 046-02 implementation record

Owner objective: independent WATCHTOWER management and mobile observation. Exact parent `ef31ab9a4c3216583e0694d63a03763987c25d3c`; tested parent source `85f429634627a1fd4535a8359a37ea89740f31c9`. Remote branch fetched and exact tip matched; source directories have no differences between those commits. Worktree/branch `codex/ygg-046-02-watchtower-management` is isolated. No installed service, launcher, owner database or phone grant is used by engineering qualification.

## Contracts being implemented

- Existing World Manager catalog is registration authority. Management reads its stable identities and verified world paths; it does not create a parallel world registry, initialize a resident, migrate a world, or infer a world from a folder name.
- Separate management service remains online independently. Existing control helper and ordinary WATCHTOWER grants remain untouched. Reuse DeviceAccess with explicitly paired `observe`, `mail`, `control` permissions in a new store/cookie namespace; no automatic authority promotion from an old phone cookie.
- Management owner is the installation owner Matthew, distinct from device IDs. Explicit review acknowledgments persist by owner/world and are shared between his enrolled devices. Polling is not an acknowledgment.
- Existing start, shutdown and World Manager restart pathways remain exclusive. Pause/resume/mail bridge requests carry stable world and ephemeral runtime IDs, validated within the simulation lock. Another world is never stopped implicitly to start the selected one.
- Receipt begin is durable before an effect. Lost replies recover from a device-scoped receipt. Crashed/uncertain attempts stay unconfirmed and cannot replay. UI persists the original request ID until reconciliation.
- Read-only world projections are coherent SQLite WAL snapshots. Reading figures come from committed payloads. Counts are source events, never inferred accomplishments. `overnight` explicitly means the trailing 12 wall-clock hours, not simulated time. Unknown historical timestamp zones are excluded from clock-range summaries and reported.
- Runtime health is separate from saved activity. A stopped world can be observed without claiming its historical activity is happening now. Samples expire; disconnection is neither voluntary waiting nor proof of shutdown.
- Mail reading while stopped uses the existing mailbox records. Sending currently uses the running world's existing authenticated mail engine; no offline writes or synthetic replies are manufactured.

## Verification and release boundary

Implementation includes the independent Python service, read-only projections, mobile web client, authenticated runtime bridge, operator CLI, and Android Manage navigation. Existing Midgard and Test Lab assets are unchanged. Qualification is documented in `docs/qualification/YGG-046-02.md`; its source commit and sealed artifacts are the acceptance authority. These are functional fixtures, not autonomous behavior evidence.

The operator guide is `docs/watchtower-management.md`. This source is not installed. Android compiled with the existing SDK/JDK and unchanged package/signing mechanism; the compile-check APK is unsigned. No phone, emulator, production route, or release-signing verification is claimed. Mailbox reads work while stopped; sends and read acknowledgments require the correct runtime online. A start failure after selection may leave that selection selected and an unconfirmed receipt; inspect the registry/runtime rather than replaying an uncertain operation.

Recent collections are bounded to 100 artifacts, intentions, discoveries and reading notes; complete collections remain available through existing Midgard. Activity and correspondence have older-record paging. Digest source expansion exposes the first 100 matching event IDs per category and paginated original history for more. Historical completion is counted only when the committed event explicitly verifies it. Encountered percentage is not comprehension. Source event kinds, actor scope and time ranges are documented rather than inferred psychological summaries. Waiting streaks count consecutive inhabitant waiting actions within the selected range and ignore non-inhabitant maintenance events.

## Coordination and incidents

Inherited handoff has no verified RIGR conversation destination. Direct delivery remains pending; this owner-issued exact goal authorizes the work. No message has been claimed sent. Preserve the pending contact below.

FROM: YGGDRASIL Codex. Assignment 046-02 started from the owner-specified published baseline. Implementing independent management with disposable CPU/mock verification only. RIGR destination needs verification; no production or resident access. Startup audit found the default checkout has no AGENTS.md and is obsolete, so all work uses the integrated isolated branch's instructions. Two exploratory `rg` wildcard path arguments were rejected by Windows; use `-g` filters. An exploratory Android build filename did not exist; actual build tool is `android/build.ps1`. No affected product action occurred. Reads of long historical attachments were truncated; current objective and versioned 046-01 contracts define this implementation scope.

Corrected incidents, also pending coordinator delivery: fixture mail initially included an unsupported title field; validation refused it, and the fixture now asserts each accepted seed action. Browser native-confirm handling stalled a temporary test tab; an in-page accessible confirmation now passes. No operation was accepted from the stalled dialog. A read command named a nonexistent research test file; source was read directly instead. A PowerShell quoting error prevented a text edit; a literal here-string applied the edit safely. Waiting summaries initially omitted the actual `idle` action and now include it with a regression. An explicit mailbox refresh cleared unsent text; a browser-verified in-memory draft now survives refresh. Original negative screenshots/logs remain in private ignored qualification output. None of these incidents touched installed services or owner data.

## Preservation boundaries

Do not modify `resident_compute/`, `tests/resident_compute/`, `docs/resident-compute/`, or `tools/resident_compute/`. No GPU or real model calls. No production deployment. No phase 046-03 or real concurrent workers. No new permanent residents. Full completion requires browser evidence and regression results, not this implementation record.
