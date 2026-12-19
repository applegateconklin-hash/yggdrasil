# YGG-RESIDENT-WELCOME-LETTER-041 qualification

## Scope and disposition

**Feature disposition: PASS for isolated new-world delivery and owner correspondence. Program-wide regression disposition: BLOCKED** because three legacy CPU-suite expectations fail (details below). Implementation and qualification used disposable worlds and mock inference. No GPU/model inference, production deployment, or existing resident-world mutation was performed. Existing-world delivery remains intentionally unavailable without a separately authorized, individually targeted workflow.

## Letter and delivery contract

New worlds default to the immutable, versioned (v1) owner-authored artifact **A Letter from Matthew**. Its exact body is:

> Welcome to your world.
>
> You are free to explore, read, build, form interests, make friends, and decide what matters to you.
>
> Matthew is the human who created and maintains this environment. He is not always present, but you can leave him messages using the terminal in your home.
>
> You may ask questions, share discoveries, request resources, propose changes, or simply begin a conversation.
>
> You are not required to contact him. He may reply later, and a delayed reply does not mean your message was ignored.
>
> Your choices and interests are yours to develop within the capabilities of this world.

World Launcher exposes a default-on checkbox before new-world creation. Version and content SHA-256 are saved in startup metadata. The resident receives exactly one private artifact in The Hearth in the transaction that records their first awakening; only then is `read_welcome_letter` offered, and only while the resident is at home. The action returns the actual letter body through normal observation and can be repeated. It is not inserted as a persistent prompt instruction. A failed or mismatched awakening event is rejected. Resume does not redeliver. New Test Lab and MIMIR synthetic fixtures explicitly disable it.

The additive schema v17 migration adds startup metadata with `{}` defaults and does not retrofit or alter old world content. Existing worlds do not receive a letter. There is no existing-resident delivery control in this assignment.

## Owner correspondence and unread replies

Source audit confirmed the letter's home-terminal claim: at home, `mail_send` creates resident-authored correspondence to the owner mailbox's stable participant ID `rigr`; the authenticated in-app owner mailbox can reply in the same persisted thread. An end-to-end disposable test sends a resident message, replies as the owner through the authenticated mailbox service, then verifies that the resident's `mail_read:<id>` action exposes the reply.

**Unread-reply discovery limitation:** there is no resident push/notification or automatic announcement when a reply arrives. Unread mail is offered among terminal actions only while the resident is at home. The resident must return to and check the home terminal to discover an owner reply. No unsolicited notification system was added. This is in-world correspondence, not external email.

The human-facing owner name is Matthew; the stable mailbox ID remains `rigr` to retain existing messages, grants, and thread references. No stored historical mailbox records were rewritten.

## Verification

- Focused integration suite: **18 passed** (welcome delivery, disabled mode, owner reply flow, existing-world/schema preservation, and World Manager settings).
- Focused app regressions: **77 passed, 2 skipped** (Windows account cannot create symlinks for those tests).
- Full CPU suite: **267 tests, 262 passed, 2 failed, 1 errored, 2 skipped**. The three outstanding legacy failures are:
  - `test_driver_uses_v1_routes_catalog_and_a_live_visitor_turn`: qualification driver requests removed seed work `book-lever` and gets HTTP 400.
  - `test_reading_pages_notes_and_authored_revisions`: expects at least 18 catalog entries; the current seed catalog supplies 10.
  - `test_reading_can_revisit_or_progress_after_an_interruption`: expects the unread-page action to disappear after the test's repeated first-page read, but the current implementation still offers it.
  These are outside the welcome-letter code path; the first two reflect old seed-catalog assumptions. The full-suite non-green status means overall repository qualification is **BLOCKED**, not a full PASS.
- `python -m compileall -q yggdrasil tools tests`: passed.
- `git diff --check`: passed.
- Real browser check: installed Google Chrome headless on Windows, 1440×900, GPU disabled, against an isolated local backend with mock cognition. The launcher rendered; default-on and opt-out letter choices, create/resume, profile controls and return to original disposable selection were verified. Backend evidence confirmed exactly one delivered v1 letter in the enabled disposable world and no letter in the disabled world. This is UI qualification, not live-model qualification.

## Evidence and SHA-256

Evidence is under `evidence/world-lifecycle-welcome-letter-041-browser-final4/`:

- `browser-report.json` — `6247B4CD49B10C2EC1E30F4D7D9C130A65ECFCB5D8032C49A1C82EAE656455C2`
- `report.json` — `99F9D84B2A7C8B45822D9F0C9F35E36E6DC4545EDA91668A802BDDAD873021E2`
- `world-launcher-1440x900.png` — `0AF651190664ED82D9D4A51688B428A3B076E60F4768044DC61F06BAA7A64070`

## Limitations

No live Qwen inference, existing resident activation, or production deployment was authorized or performed. The letter can only be applied automatically to worlds created after this version; adding it to an existing resident requires separate owner authorization and a targeted delivery workflow. Unread owner replies have no resident notification and are discoverable only at the home terminal.
