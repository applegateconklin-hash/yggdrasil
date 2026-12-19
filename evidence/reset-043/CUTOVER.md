# Assignment 043 — final reset and installed cutover

**Disposition: PASS for the owner-authorized clean-slate cutover.** No permanent resident was created or awakened; no GPU inference ran.

Matthew's exact 1,762-file manifest was verified for SHA-256, physical IDs, sizes, canonical paths and ownership. The old standalone Test Lab backend stopped gracefully after worker and lease checks. All 1,762 approved files (3,789,761,368 bytes) were removed. Its private receipt SHA-256 is `e309fdd1be74254d15c62b6bcb84406ab438e1cc9a28246ca212e7848f620e5d`.

Windows then exposed a distinct older Test Lab index at the same logical path. The prior report correctly stopped. Matthew separately authorized that exact physical file. Its receipt SHA-256 is `542eacb4fe7fb9ec893e534ddcec1205a7033c9beb665c9b75c7e982fefab709`. After removal, the logical path and associated SQLite sidecars were absent. Only the protected clearance key and worker lock remained in that directory.

The qualified World Laboratory source was staged as a versioned release and matched the engineering source files byte-for-byte. The normal YGGDRASIL, Fresh Awakening and standalone Test Lab desktop shortcuts now point to that release. The installed World Laboratory started from the shortcut on localhost port 8765 with `world=null`, `model=null`, zero registered worlds and three startup profiles. No world database was created. The standalone Test Lab started from its shortcut on localhost port 18765 with zero configurations, zero runs and zero clearances. Both processes remained running at handoff.

A targeted SQLite scan of the approved runtime roots found zero old databases containing both world and events tables after the reset. The installed World Manager content inventory reported 100 unique library books, 13 places and 14 objects; none of the eight retired Genesis titles appeared. The packaged 100-book ZIP passed integrity checks. Shared security keys remained present.

Actual installed Chrome headless screenshots were captured privately: the World Laboratory showed “Ready · no worlds registered” with the first-world controls; the standalone Test Lab showed an empty configuration and run rail with a connected backend. Read-only API checks confirmed the same state. Creating a permanent world and inference were deliberately not tested or performed under the owner's instructions. Prior disposable tests cover the creation path; this cutover qualified the empty installed state.

Private full-path receipts, shortcut backups, process evidence and screenshots are retained under the isolated worktree's ignored `evidence/runs/private/`. The final private installation receipt SHA-256 is `5ab1e9796dd98b37eb041b5b6e28a04fd778355e54ee6edbba6d20c34bc6bb40`. The previous application source remains on disk for code recovery, with its approved legacy resident databases removed. The source repository and historical Git evidence were not rewritten.
