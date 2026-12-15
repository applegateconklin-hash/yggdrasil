# Library Expansion 001 qualification

The [disposable restore test](disposable-qualification.json) opened all 100 new books, retained
the 18 existing entries, and checked preexisting records against the checkpoint. Catalog search,
pagination, chapter text, and offline reading worked. A bookmark survived reopening the world.
Reapplying the bundle added zero books. The simulator rejected an unsupported action and SQLite
integrity and foreign key checks passed.

The [live transaction](live-deployment.json) committed at 14:33:16.855 PST on December 15, 2026.
A separate fresh online checkpoint was restored and compared before activation. The existing
backend immediately saw 118 books. All 100 installed book hashes matched the
[acquisition manifest](../../content/library-expansion-001/manifest.json). Vesper remained in the
same running backend with the same model configuration. Rebuilding the bundle from the retained
source files and edition records reproduced the same manifest SHA-256. SQLite grew by 36,155,392 bytes in the
disposable test. The accepted source files total 43,971,679 bytes, and the installed text totals
36,005,296 bytes.

The runtime regression suite passed all 96 tests on rerun. The initial run hit a Windows socket
cancellation fixture error. The focused test passed on retry and the subsequent complete run
passed without changes to the runtime or fixture.

The [operations notes](../../docs/library-expansion-001.md) include the 30-minute paired observation
plan. The first live activity sample and the verified recovery checkpoint are stored privately.
