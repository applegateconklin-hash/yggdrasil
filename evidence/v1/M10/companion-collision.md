# M10 companion movement and placed objects

A disposable Windows Chrome test reproduced a cat that stayed at its garden position after the resident reached the Hearth. The crafted bench was 22.023 world units from the cat, within its 24-unit collision boundary. The interrupted pre-fix endurance run had a final completed sample at 240.0 seconds. Its disposable backend saved and stopped before the isolated Ollama process exited. [Reproduction and shutdown record](companion-collision-and-recovery.json).

The placement validator now protects the garden cat's usual position before adoption and its live position afterward. The environmental worker lets a cat in a previously saved overlap walk outward without crossing the object. The clean test revision was `f0b8e1e56d1c38dd69949bac5db5de380af55749`.

| Test | Result |
| --- | --- |
| Current creation and movement sequence | The resident used three pieces of delivered Lumber to make a bench, placed it in the garden, and later walked to the Hearth. The cat changed position 17 times in 56 samples. It continued moving while one deterministic inference request was held. [Garden view](garden-companion-and-bench.png). |
| Restart | The placed bench, resident identity, companion ID, name, familiarity and rest state all reopened. Chrome showed the same cat inside the Hearth. SQLite integrity and foreign keys passed. [Hearth after restart](hearth-companion-after-restart.png). |
| Earlier world recovery | A separate copy of the failure recovered using ordinary environmental ticks with its old bench still at the same coordinates. The cat reached the Hearth in 11 distinct sampled positions. The resident, cat identity and familiarity stayed intact. The original disposable database matched its checksum. [Results](companion-collision-and-recovery.json). |

All 88 automated tests passed on Windows. The same runtime passed the browser, isolated WATCHTOWER, World Manager, native startup diagnostics, disposable cutover, public weather, browser sound and live public Archive regressions. The companion sequence used deterministic proposals on the normal action and rendering paths. The running Genesis installation stayed separate. [Exact-candidate regression reports](companion-runtime-regressions.json).
