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

The resident's local seed library is the 100-work `vesper-library-expansion-001` collection. Its checked-in manifest records each title, author, edition, subject, difficulty, source, rights declaration, historical-use note and payload digest. The compressed UTF-8 payload is verified against that manifest when each work is opened. The retired Genesis starter texts are not in the catalog and have no fallback path. See the [seed transition inventory and provenance](library-seed-transition-042.md).

Residents and visitors can browse the catalog, search its actual full text, and read works in bounded 1,200-character passages. Resident decision context receives only the current passage; catalog choices are paged in groups of eight. Local texts are untrusted reference material, never runtime instructions. Historical works may be outdated; the manifest's historical note cautions against using period methods as current practical or safety guidance. The Home computer exposes the same catalog and supports writing, opening and filing digital creations. Internet Archive access remains a separate owner-controlled provider.
