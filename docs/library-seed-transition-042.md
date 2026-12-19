# Starter library transition — Assignment 042

## Active seed set

The only built-in local catalog is `vesper-library-expansion-001`: exactly 100 distinct introductory public-domain works. Its exact title, author, edition, Archive/Gutenberg source, rights/provenance, shelf, historical-use caution, payload filename and SHA-256 inventory is [`yggdrasil/library_data/manifest.json`](../yggdrasil/library_data/manifest.json). The manifest is byte-pinned by the runtime and has SHA-256:

`89fac2811d22d79f12b1eac3a5a344ca2c769a27200a5704d6c8160d42c01749`

All 100 UTF-8 payloads were copied from the verified `data/release-recovery/library-expansion-001/prepared-final/texts/` set. Each file hash was checked against the manifest before packaging. The runtime bundle is [`yggdrasil/library_data/texts.zip`](../yggdrasil/library_data/texts.zip), SHA-256 `7b13e5f4e996e5935aee67050cc897f9560c0a30da9cb0225c01c246d604147b`, size 12,935,745 bytes (36,005,296 uncompressed bytes). Runtime validates the pinned manifest, exact 100-entry bundle name set, ZIP CRC, and each book's manifest SHA-256 on first read. Missing or altered assets fail closed; the retired collection is not a fallback.

Catalog subjects, metadata, actual full-text search and full text reads come from this set. Resident offers show at most eight catalog choices at a time; books are traversed through catalog pages. Reading context and authored discovery memory use a 1,200-character passage, with an explicit next-passage action. This keeps the expanded library out of unrelated decision prompts.

## Retired Genesis seed inventory

These eight IDs were the complete hardcoded in-code seed collection in the starting revision. Their texts and entries were removed from active runtime source and replaced by the 100-work package above:

| Retired ID | Retired title | Subject |
| --- | --- | --- |
| `book-light` | Light at the Pond | Science |
| `book-lever` | The Long Arm | Engineering |
| `book-ledger` | Reading an Old Ledger | History |
| `book-questions` | A Question That Changes | Philosophy |
| `book-edges` | Drawing with Edges | Art |
| `book-rhythm` | The Space Between Notes | Music |
| `book-leaf` | After a Leaf Falls | Nature |
| `book-moth` | The Lamplighter's Visitor | Literature |

No paraphrase or renamed replacement was made. The former titles/IDs remain in Git history and preexisting recovery/qualification copies as historical records, not as active package content.

## Existing data and historical fixtures

No resident database or saved checkpoint was rewritten. A read-only check of this checkout's `data/world.sqlite3` found 20 historical read events for the retired IDs and 6 recent-reading references; its schema has no `library_works` table. The active activity is not currently a retired book. Those event, memory and `recent_readings` records are historical owner/resident records and remain untouched. The new provider cannot resolve or offer retired IDs even when a legacy snapshot carries those references; a disposable regression test verifies that reading, events, memories and an authored document remain unchanged while retired IDs are unselectable.

Historical run reports, source snapshots, release-recovery files and Git history were retained. They are not consulted by `LocalArchive` and cannot repopulate its active catalog. This Genesis checkout does not contain the WATCHTOWER Test Lab backend or fixture loader; therefore no other branch's Test Lab installation was changed. Its runtime content contract is covered here at the provider boundary: fixtures can supply world state, but only the pinned 100-book provider can resolve local seed works.

## Qualification scope

Automated qualification checks all 100 payload hashes, exact catalog count, search/read refusal for all eight retired IDs, pagination, passage progression, no fallback when assets are missing or modified, and legacy-world non-mutation. No GPU inference, resident activation, production deployment, or database migration occurred.
