# Owner welcome trail qualification

Candidate source: `c6e015b7aed2b538191609aa0b24731543838d64`. Exact six note texts are in [the trail documentation](../../docs/welcome-trail.md).

Automated qualification: 98 tests passed on Windows, including opt-in create and fresh awakening, default-off fresh creation, no note before awakening, stable text and identifiers, room-local offers, ordinary read action, observer and visitor rendering visibility, restart persistence and preservation of the prior world. The unmodified owner Vesper database was not selected or migrated.

Real local-model disposable trial: 300.69 seconds from awakening, `qwen3.8:27b` digest `aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813`. The resident selected 24 accepted actions without visitor input or scripted choices: awakening, seven note reads, five moves, four inspections, three reflections, one craft, one adoption, one cat interaction and one idle. The read-note sequence was Hearth → Fern Garden → Birch Crossing → Foundry → Foundry again → Birch Crossing again → Archive. The resident inspected the pond, workbench and storage, and created one persistent workbench artifact. It did **not** reach North Woodland before the cutoff. All six notes were stored after awakening and survived the checkpoint; no inference errors occurred. Repeated reads and skipping a suggested stop remain legal.

`action-trace.csv` contains only ordered action kinds and choice IDs; authored text is excluded. Its SHA-256 is `0a792c31793cebe542cf399c0cde27c93454475d5eda499eeb15e86831920d79`. The full raw action export and restorable SQLite checkpoint remain in private local recovery storage. Raw export SHA-256: `dc8d2bb7903474651c1de0b1df42b745c3dffea20bd04a90fdfadfa8882ad5a9`. Verified checkpoint SHA-256: `fbd5fd1de90b8b1a24b3524b767f0b517cc507e7548c1ae4498bf3ebfc442952`.

**Disposition: PASS for the optional disposable-world capability and local visibility checks.** No owner world was changed to enable the trail. Production activation is a separate decision after owner review.
