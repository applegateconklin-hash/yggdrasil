# V1 requirements and scope

This register maps the owner’s program sections to the [plan](PLAN.md) and [acceptance checks](ACCEPTANCE.md). All V1 behavior below is intended work. The [progress register](PROGRESS.md) records actual completion.

## M00 · Continuity (sections 0–4, 15–16)

One existing resident continues with the same history, possessions, relationships, chosen identity and settings. Follow [preservation](PRESERVATION.md). Retain the one-click Windows experience, local model switching, browser-independent operation, observer, visitor, administration, desktop diagnostics and recovery. No model downloads, paid services, cloud fallback, startup task, privileged changes or unrelated edits. Keep the machine available for CAD, slicing, printing and other owner activity.

### World Manager Amendment 002

[World Manager Amendment 002](../../design/WORLD-MANAGER-AMENDMENT-002.md) adds local Administrator controls across M00, the M05 interface and M10. Restart reopens the same selected backend world with the same identity and records. Save checkpoint creates a named verified SQLite snapshot. Restore previews the checkpoint date and resident, requires confirmation, refuses other lineages and keeps a verified pre-restore checkpoint.

Start fresh confirms a new independent awakening and lets the administrator reuse the terrain seed or generate or select another. Archive the previous complete world intact. Create another world starts a separate named lineage with independent storage and no imported memories or inherited identity. No confirmation dialog requires a reason, and no operation automatically purges a saved world.

List available and archived worlds with label, resident when available, creation date, last activity and selection. Validate integrity, identity and lineage before switching. Stop the previous simulation cleanly and prove one active model scheduler. Persist selection atomically and retain the prior selection after a failed cutover. The installed Vesper world remains the default until explicit owner selection. Keep backend reconnect, the Windows shortcut and existing recovery paths functional. Visitors, the inhabitant and remote clients cannot operate the manager.

## M01 · MIDGARD (sections 2, 5, 14)

- Build approximately 160 × 160 tile equivalents. Report terrain coverage against 35% meadow, 30% woods, 15% developed, 10% river and banks, 10% clearings and future land. Classify each primary tile once and track paths and detail as overlays. Document deviations for access and composition.
- Preserve The Hearth, The Archive, Fern Garden, The Foundry, Birch Crossing and South Gate, existing IDs, rooms, furniture and supported actions. Keep a small cozy settlement with connected entrances, interior interaction points, commons and southern visitor arrival.
- Connect northern woodland, western forest, southern wildflowers, eastern river, banks and far shore via natural paths and a real bridge. Include scenic seats, observation points, clearings and open parcels. Stable seed, chunk boundaries, obstacle footprints and discovery must work without a browser. Resident choices include local exploration and return journeys.
- Offer smooth pan, continuous zoom, follow, return to village, location labels, selection, keyboard and touch navigation. Preserve readable actor and activity markers, movement, pause, waiting, model loss and connection cues. Separate camera gestures from visitor commands.

## M02 · Artwork (section 6)

Keep Genesis warmth, muted woodland greens, earthy wood, soft shadows and recognizable silhouettes. Build original editable Canvas/vector families and variants with matching scale. Retain suitable interiors and improve them. Generate a review sheet from the actual render functions. Catalogue IDs, variants, category, source, provenance, license terms, drawing use and entity mapping for all assets.

| Group | Required coverage |
| --- | --- |
| Ground | Meadow and grass textures, several flower shapes and colors, ferns, clover, moss, mushrooms, shrubs |
| Trees and water | Saplings, deciduous, evergreen, birch, riverside trees, reeds, cattails and aquatic plants |
| Landscape | Pebbles, stones, boulders, logs, stumps, branches, leaf litter, paths, banks, bridge, benches, fences and garden objects |
| Settlement | Home, library, workshop, garden, commons, visitor gate, functional furniture, resident and visitor |
| Life | Squirrel, songbird, mouse, butterfly, frog and optional companion. Draw idle, walk, run, flight, perch, forage, hop and rest as applicable to simulation state. |

## M03 · Ecology (section 7)

Seed by habitat. Start with 250–400 mature trees, 80–150 saplings, 150–250 shrubs, 200–400 flower patches, 100–200 ferns and mushrooms and 80–150 rocks and logs. Record actual counts. Protect entrances, trails, bridge and buildable parcels. Derive incidental texture deterministically. Assign durable IDs to interactive instances, with modifications surviving regeneration.

| Configurable population | Behavior to simulate and observe |
| --- | --- |
| 6–12 squirrels | Ground foraging, tree association or climbing, retreat from disturbance, caching where supported |
| 12–24 songbirds | Daylight flight, habitat choice, perching, feeding and rest |
| 4–8 mice | Sheltered exploration, hiding and foraging at dusk or night |
| 8–16 butterflies | Flower visits, weather and daylight dependent flight and rest |
| 3–6 frogs | Riverside hops and rest, increased wet-weather activity |

Use inexpensive individual state machines, spatial queries and checkpointed random state. Keep nature moving during reading, rest, generation and absence of viewers. Deliberate pause freezes progress. Defer mortality, predation, breeding, genetics and survival pressure.

## M04 · MIMIR (section 8)

Filter visible objects and people by actual position, distance, obstruction, room and discovery. Model bounded hearing cues, interaction and materials, weather, temperature, plants and wildlife. Provide known destinations, adjacent unexplored opportunities and memory of distant places with dates. Hidden changes enter through a later observation or communication.

Separate direct observations, recalled episodes, learned reports and uncertain interpretations. Store source IDs, time, actor and context. Retrieve recent context plus relevant older experiences, semantic discoveries, preferences, places, relationships, conversations, intentions, goals and projects. Consolidate through derived, source-linked indexes or summaries. Preserve originals and bounds on prompt size. Support voluntary revisions to name, self-description, interests, hobbies, favorites, preferences, routines, projects and goals with traceable evidence. No prescribed work, personality, activity quotas or inference traces. Reading, exploring, socializing, abandoning work, resting and waiting are legitimate.

## M05 · Personal Archive (section 9)

Provide silent owner observation and complete read-only detail for journals, shared and private writings, unfinished drafts when present, memories, discoveries, preferences and interests, goals, projects, relationships, self-description versions and chronological history. Search full text with time and category filters, stable cursor pagination and links to sources. Preserve authorship and timestamps. Reading must leave identity, records, relationships, decisions, activity, messages, unread flags and presence unchanged. No world events or notifications. Use server-enforced visitor sharing, separate owner correspondence and explicit administrator controls.

## M06 · WATCHTOWER (sections 10, 14, 16)

- Deliver one responsive installable Android web client with live observation, activity, location, pan, zoom, follow, archive, unread indicators, correspondence, connection status, visitor navigation and object interaction. Same authoritative world as Windows. No offline simulation. Mark loss of connection and reconcile by revision.
- Separate physical speech from asynchronous mail. Owner can send without entering. At the virtual terminal the resident may read, ask, respond, initiate, share an artifact or discovery, request materials, suggest changes or invite a visit. Provide opportunities without mandatory greetings, guilt, distress, dependence or reply deadlines.
- Persist stable message and thread IDs, participants, timestamps, reply and authorized artifact links, delivery and explicit read state. Deduplicate retries across devices and restarts. Acknowledge durable acceptance separately from recipient reads. Apply preferences, quiet hours, rate limits and notification deduplication. Start with optional foreground notices. Require target-device evidence for every claimed notification behavior.
- Follow [pairing and network controls](DECISIONS.md). Test access on an authorized Android device over a private connection, including away from home where practical. Host and backend must stay up.

### Conversation Amendment 001

- Give Windows a substantially taller persistent transcript that can expand and resize vertically while retaining essential controls. Leave the world alongside it when space permits. Give Android an expanded, touch-friendly full-height view. Keep timestamps, preserve existing line breaks and keep history across restart.
- Enter sends one nonempty message. Shift+Enter inserts a newline. Enter during IME composition does not send. Android has a visible Send control and multiline composition. Auto-grow within layout bounds. Preserve unsent drafts through collapse, resize and temporary connection loss. Follow the newest message only near the bottom. Preserve reading position and show a new-message indicator otherwise. Distinguish a retryable failure from a delivered message and deduplicate retransmission.
- Separate live turn-taking from cognition and physical presence from asynchronous mail. A question or invitation starts a configurable reply grace period of 90 real seconds by default. Expiring typing signals contain no drafts. While the grace period or typing is active, suppress extra unsolicited live turns. A submitted reply can receive a response immediately. Keep pending context while the resident pursues other activities. Allow a rate-limited follow-up after expiry without forcing any social behavior. Unrelated activity, environmental ticks and correspondence continue independently. Revalidate in-flight turns against reply, departure and session revisions.
- Make **I have to go** always accessible in visitor conversation. A single activation suffices. Allow an optional short note only if explicitly submitted. Record one ordinary timestamped departure with participant and session, safely deduplicating retries and concurrent submissions. Clear typing, reply wait and avatar presence, close the live turn and switch to Observer promptly without waiting for inference. Preserve history, relationship and correspondence. A later visit resumes normally.
- Present an explicit departure as temporary unavailability for the next relevant perception or decision. Allow a voluntary brief neutral farewell. Do not attach penalties, simulated distress, an obligation to return or mandatory reassurance. A disconnect, closure or typing timeout expires to neutral unavailable or unknown presence without an intentional departure event. Silent observation produces no presence. Apply the rules to any resident.

## M07 · Shared Sky (section 11)

Provide Shared Sky with a private configurable approximate reference, independent simulated weather and manual experiments. No GPS or address. Use real local civil time by default for Shared Sky, including DST, sunrise and sunset. Preserve configurable simulated speed in independent operation. Track temperature, rain, snow, clouds, wind, fog, season, reliable moon phase when available and a bounded forecast. Record source, sample and retrieval times, units and freshness. Distinguish current, cached, stale, unavailable, simulated and manual values.

One consistent snapshot drives lighting, weather cues, plants, wildlife, ambient audio and resident observations and choices. Let the resident consult a forecast at the computer and discuss conditions. Offer muted-by-default, user-enabled original or licensed birds, water, rain, wind, footsteps and night insects with volume and mute. Tie movement sounds to actual travel.

## M08 · Knowledge and creation (section 12)

- In both desktop and mobile Administrator surfaces, allow the owner to view actual Foundry material quantities and units, then confirm delivery of a supported material, a positive amount and an optional note. Use one transactional inventory and durable receipt and delivery history. Validate authorization, selected world identity, material type, limits and idempotency. Use supported correspondence for an explicit note, and expose supplies through ordinary discovery and stock inspection. Reuse the same action for eligible material requests.
- Carry the [owner’s Foundry stock request](../../design/FOUNDRY-STOCK-001.md) into stewardship and final qualification. Apply it as an additive, idempotent delivery to the verified world when the inventory release is available.

Broaden original or licensed local works across science, engineering, history, philosophy, art, music, nature, literature, practical skills and additional topics. Preserve existing IDs. Include meaningful text, source, license and attribution per work. Support browsing, search, paging, notes, bookmarks, progress, revisiting, collections, drafts, document revisions, books, stories, art and selected sharing. Providers return bounded data through a fixed interface.

Support voluntary planting, tending, collecting, crafting a bench or birdhouse, placing or moving permitted objects, notes and authored gifts. Represent inventory inputs, ownership, provenance, footprints, placement and durable project steps. Owner actions include gifts, notes, approved text additions, planting and small permitted changes. Discover changes locally. Route larger building requests to a review queue with explicit decisions and no code or automatic construction.

### Internet Archive Addendum 001

[Internet Archive Addendum 001](../../design/INTERNET-ARCHIVE-001.md) takes immediate priority following the M09 checkpoint. Allow deliberate searches by public subject, author or title at The Archive and home terminal. Let the resident inspect actual search results and bibliographic metadata, choose an eligible book, read bounded passages, turn pages, resume, bookmark, abandon, keep a reading list or bookshelf, author linked notes and recommend sources. Preserve the eight offline Genesis texts.

Persist IDs, title, author, publication information, attribution, rights, source URL, position, history, bookmarks, notes and recommendations. Observer views identify actual fetched activity and show previously discovered books, progress and notes. Read public-domain or appropriately licensed plain text only. Credentials, lending bypass, unrestricted browsing, uploads, shell commands and private query data are outside the capability.

## M09 · Companionship (section 13)

Offer optional cat adoption as the initial species. Preserve stable identity, optional naming, interaction history, familiarity, following, rest, indoor and outdoor movement with lightweight behavior. No penalties, forced care or distress. Prepare actor-scoped memories, preferences, goals, belongings, relationships, perception and shared action arbitration. Exercise isolation with synthetic IDs only. Keep exactly one autonomous inhabitant.

## M10 · Delivery (sections 15–20)

Ship source, original assets and preview, preserved references, tested migration and recovery tools, working desktop integration, mobile setup and revocation instructions, administration, configuration, diagnostics, architecture, security, performance results, limitations and roadmap. Record all mandatory [gates](ACCEPTANCE.md) and the owner activation decision separately. No claims of consciousness or production reliability. Defer native 3D, advanced construction, voice, immersive controls and additional inhabitants.
