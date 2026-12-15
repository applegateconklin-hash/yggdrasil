# World and action capabilities

Rigr arrives at South Gate. Birch Crossing joins the paths to The Hearth, The Archive, The Foundry and Fern Garden. The Hearth contains a bed, writing desk, bookshelf, computer and personal storage. The Archive has the main catalog and a reading table. The Foundry has a workbench. Fern Garden has planted beds, a pool and a bench. The map and action engine use matching locations, object IDs and room boundaries.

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
| `speak`, `reply:MESSAGE` | Starts a conversation or replies to a waiting message when Rigr is within speaking distance |

Goals and projects are optional authored entries. Progress, completion or abandonment is expressed by updating the entry with an observed event reference. The resident is free to ignore a possible objective, wait, or switch activities. Creations are exposed to observers. Visitor mode displays items the resident marks shared.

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

A future research provider can implement the existing catalog, search and read interface and return bounded resource records. Provider content remains untrusted. The Genesis implementation uses the built-in archive.
