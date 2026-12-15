# Vesper Library Expansion 001

The release adds 100 offline readings across ten subjects to the existing `library_works` catalog.
The running V1 backend reads that table on demand. The transaction adds readings and one
administrative event. Existing catalog entries, reading progress, model settings and the
world identity are verified separately. No server restart is needed.

## Sources and local format

The [acquisition manifest](../content/library-expansion-001/manifest.json) contains the original
Archive item verification, edition, rights references, canonical download URL, format, source hash,
and installed-text hash for each title. The original candidate list and substitution decision are
recorded beside it. The downloaded texts and original scans are private files on the Windows host.
Sources were checked through the [Internet Archive metadata API](https://archive.org/developers/md-read.html)
and the [Project Gutenberg offline catalog](https://www.gutenberg.org/ebooks/offline_catalogs.html).
Use the [Project Gutenberg license](https://www.gutenberg.org/policy/license.html) for the original
files and each ebook's rights record for local use.

The reader moves between numbered text sections and can save bookmarks. Chapter headings remain in
the text. The renderer presents source credits and illustration captions where present. The four math
source PDFs retain the original equations, diagrams and layout. The in-world version uses extracted
text. Descriptions, shelf names, subjects, author, and introductory
classification are embedded in the existing searchable metadata. Historic reading pages carry
context about the age of the source. All data enters the runtime as text; in-world actions
continue through the same validated action path.

## Verify and import

Save the official `pg_catalog.csv` and `rdf-files.tar.bz2` feeds in a private source directory.
The acquisition utility fetches the original Archive item records and full texts with bounded
concurrency. The PDF conversion requires PyMuPDF.

```powershell
python -m tools.acquire_library_expansion <private-source-dir> --metadata
python -m tools.verify_library_rights <private-source-dir>
python -m tools.acquire_library_expansion <private-source-dir>
python -m tools.convert_library_math <private-source-dir>
python -m tools.prepare_library_expansion <private-source-dir> <new-bundle-dir>
python -m tools.qualify_library_expansion <verified-restored-checkpoint-manifest> <bundle-dir> <new-qualification-dir>
```

The text downloader may report four unavailable Gutenberg plain-text versions. The math
converter uses the original Archive PDF for those four entries and verifies each against the
Archive file hash. The preparation step requires all 100 ultimately usable records.
Before a live import, use the existing SQLite online backup and restore verification. Match
the configured database and world identity, then run the transaction with the sealed backup
manifest. Confirm with the same running backend's `/api/world` response and the new book hashes.

```powershell
python -m tools.import_library_expansion <selected-world> <bundle-dir> --expected-world <world-id> --backup-manifest <private-manifest>
python -m tools.library_expansion_metrics <selected-world> <bundle-dir>/manifest.json --after-event <activation-event-id>
```

Applying the same verified bundle a second time adds zero entries. A conflicting existing
identifier or title aborts the transaction. Keep the original recovery checkpoint as a
separate recoverable copy after activation so newer world history remains available.

## Thirty-minute exploratory follow-up

1. Make two disposable saved worlds from the same sealed checkpoint. Keep the original catalog
   in one copy and apply this library bundle to the other. Match the starting location, activity,
   model, token allowance, context, other inference settings, and Archive connectivity.
2. Run separate 30-minute autonomous sessions in counterbalanced order with one inference
   workload at a time. Use independent saved-world pairs if repeating. Offer the ordinary
   world choices and let the resident choose whether to visit, search, read, write, or rest.
3. Record start and end event IDs and compare library arrivals, unique books opened, subject
   coverage, search attempts, first-time completed actions, consecutive repeats and accepted
   actions. Distinguish books found from books opened and individual passages read.
4. Report the observation horizon and the number of completed decisions. Attribute behavioral
   differences to the library expansion only when the repeated observations support it. Store
   raw world histories privately with the paired snapshots.
