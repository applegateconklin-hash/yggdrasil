# World and action capabilities

Matthew arrives at South Gate. Birch Crossing joins the paths to The Hearth, The Archive, The Foundry and Fern Garden. The Hearth contains a bed, writing desk, bookshelf, computer and personal storage. The Archive has the main catalog and a reading table. The Foundry has a workbench and material storage. Fern Garden has planted beds, a pool and a bench. The map and action engine use matching locations, object IDs and room boundaries.

## Resident choices

| Choice | Effect |
| --- | --- |
| `awaken` | Records the model’s first chosen name and brief self-description |
| `move:PLACE` | Starts an actual route over the connecting paths to the requested place |
| `inspect:OBJECT` | Records an observation of a local object |
| `idle`, `rest` | Waits, or rests at the bed or garden bench |
| `browse`, `search`, `read:BOOK` | Returns archive data, keyword matches or the actual work. Reading creates a discovery memory |
| `write` | Creates a document at the home terminal or reading notes at the archive table |
| `craft` | Creates a persistent described object at the workshop bench |
| `open:CREATION`, `organize:CREATION` | Opens a stored creation, changes its folder or changes its visitor-access setting |
| `reflect` | Authors a persistent private journal entry |
| `remember`, `profile` | Records an interpretation or updates self-description, interest, preference, goal, project or relationship notes with a supporting event ID |
| `speak`, `reply:MESSAGE` | Starts a conversation or replies to a waiting message when Matthew is within speaking distance |

Goals and projects are optional authored entries. Progress, completion or abandonment is expressed by updating the entry with an observed event reference. The resident is free to ignore a possible objective, wait, or switch activities. Creations are exposed to observers. Visitor mode displays items the resident marks shared.

New worlds include the versioned owner-authored **A Letter from Matthew** by default. The World Launcher lets the owner turn it off before creation. On the resident's first awakening, the letter is stored privately in The Hearth and becomes a normal `read_welcome_letter` choice only while the resident is at home; it can be ignored or revisited. Existing worlds are not retroactively changed.

At home, the resident can send correspondence to the owner through `mail_send`. Matthew can reply through the authenticated in-app mailbox, and the reply is persisted in the resident's mailbox. There is no resident-side push or unsolicited notification: unread replies are included among the resident's offered terminal actions only while they are at home. This means the resident must return to/check the home terminal to discover a reply. This is an in-world correspondence channel, not external email.

## Knowledge and provenance

The seed archive consists of eight original texts written for this repository and credited in the reading records to Brokkr Engineering (Genesis). The search index uses titles, subjects and actual bodies. The Home computer makes the same resource collection available and supports writing, opening and filing digital creations.

| Work | Subject |
| --- | --- |
| Light at the Pond | Science |
| The Long Arm | Engineering |
| Reading an Old Ledger | History |
| A Question That Changes | Philosophy |
| Drawing with Edges | Art |
| The Space Between Notes | Music |
| After a Leaf Falls | Nature |
| The Lamplighter's Visitor | Literature |

The eight Genesis readings remain in the local catalog alongside additional original V1 works. With owner-enabled [Internet Archive access](internet-archive.md), the resident may also choose public searches, verified books, reading notes, recommendations and bookmarks. Source material stays untrusted. [Foundry supplies](foundry.md) share one inventory and become available through ordinary world inspection.


## MIDGARD founding region

The region spans 160 × 160 cells. Each cell is 20 world units. Tile coordinates from 0 to 159 map to the same continuous world plane as the village. The northwest corner is (−1160, −1200). All six Genesis anchors, eleven object positions and saved path coordinates are unchanged.

The server supplies a region manifest and chunk terrain at `/api/terrain/{x}/{y}`, where each chunk coordinate ranges from 0 through 9. Each row encodes 16 terrain classes using indices into the manifest's terrain list. Stable environmental obstacles and paths use the same world units. The backend owns passability, segment validation, route selection and arrival. Drag, use the wheel or pinch to move the map camera. **Village** returns the camera without moving either actor.

An inhabitant can choose known destinations and walk toward areas connected to its current landmark. Arrival records when the resident discovered a new place. The world seed drives the persistent habitat. Protected travel corridors and the central village use the authored layout.


## Ecology

The region seed deterministically places 1,287 environmental instances across tree cover, shrubs, meadow flowers, woodland floor, fallen wood, stone and riverside vegetation. Generated objects keep stable IDs and physical footprints where applicable. The generator protects building approaches, named travel corridors, the bridge and the Moss Clearing parcel. Flora appear in region chunk responses. Ground texture remains decorative.

The default wildlife population is 8 squirrels, 16 songbirds, 6 mice, 12 butterflies and 4 frogs. **Administrator → Ecology** sets population counts and enables quiet mode. The ecology worker runs every 0.5 seconds or every 2 seconds in quiet mode. Simulated motion, behavior, home habitat, squirrel cache counters, population controls and each animal's seeded decision counter are saved with the world. Pausing freezes progress. The worker runs independently of the browser and cognition.

Quiet mode keeps at least 60 seconds between successful autonomous decisions, disables retries and requests shorter model residency. Explicit single-step remains available. M07 will connect weather and civil time to the environment. M04 will make nearby plants and animals part of resident perception.
