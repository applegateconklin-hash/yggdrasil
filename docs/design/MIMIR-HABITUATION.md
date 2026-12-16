# MIMIR habituation and curiosity

Use **Enable habituation signals** in Administrator, or submit `{"habituation":true}` through the
ordinary authenticated configuration endpoint. The setting is per world and defaults to off.
Disabling it retains the accumulated record. Existing worlds use the same database schema.

Committed resident actions update their own compact record in the same transaction as the
action. Repetition decays over 2, 15, and 120 minutes of simulation time. The feature stores bounded
action and subject exposures, scene fingerprints, journal theme fingerprints, and evidence links
to repeated voluntary engagement. It begins collecting when enabled and keeps the original
journals, memories, books, bookmarks, and resident-authored profile intact.

Scene evidence uses nearby objects, wildlife, people, available materials, constructed objects,
and discrete outdoor weather. Exact coordinates and clock changes do not count as discoveries.
Journal themes use normalized word fingerprints and overlap. Distinctive paraphrases with little
shared vocabulary can evade this detector. The original journal text remains in the archive.

New passages, completed crafts, substantial revisions, and work on continuing pursuits can
reduce repeated-action pressure. Revisiting the same passage, inspecting an unchanged target,
or repeatedly waiting in the same conditions can increase it. Rest and waiting for an actual
pending Archive request remain ordinary choices. Only existing validated choices appear in the
advisory list. There are no bonuses or action requirements. Evidence of voluntary engagement
can appear alongside the resident's own intentions without editing their profile.

## Qualification

The optional component can be compared on the same source and sealed disposable input with
only the habituation flag changed. The seed contains historical fixture decisions. The
qualification counts only the real model's subsequent autonomous actions.

```powershell
python -m unittest tests.test_habituation
python -m tools.qualify_habituation <new-private-output-dir> --seconds 900
```

Use `--reverse` and a fresh directory for a counterbalanced pair. The Windows driver uses the
installed Qwen 27B weights on a bounded CPU-only endpoint. Both arms use a 4,096-token context,
640 output tokens, and an equal 240-second timeout to accommodate CPU inference. Keep the
seed checkpoint, action CSVs, latency logs, and detailed outcomes private. Compare accepted
actions, repeated themes, reading progression, practical completions, and continued intentions.
Short CPU observations provide exploratory evidence. Production qualification and activation
require their separate authorization and qualified runtime.
