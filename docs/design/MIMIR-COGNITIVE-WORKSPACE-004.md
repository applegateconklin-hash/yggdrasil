# MIMIR cognitive workspace 004

**Status:** isolated opportunity prototype; no production activation or behavioral qualification.

The architecture keeps one local Qwen decision call and the existing action validator. A future bounded cognitive frame will combine direct perception, source-linked episodes, encountered knowledge, active intentions, procedural receipts, and resident-specific engagement observations. Events, authored profiles, journals, reading receipts, and artifacts remain authoritative. Derived indexes must be rebuildable and distinguish world facts, communicated material, source claims, and the resident's interpretations. No service selects actions or automatically edits personality.

## First vertical slice

`opportunities.project` reads the actual offered action IDs, known route data, local scene, and the last 128 committed resident actions. It adds a bounded `opportunities` section to the existing observation. Routes identify their source as a known route and show a map description only for the village or a discovered place. Local cards distinguish directly visible targets from actions merely available at the current location. They show a prior committed event and factual reading/catalog receipts where available. A target-change flag appears only for visible targets compared across consecutive views of the same place. Cards never grant an action; the normal validator remains authoritative. Every offered action, including reflection, rest, and idle, remains available.

This slice tests whether more useful descriptions of legal alternatives improve grounding. It does not implement new memory ranking, habituation, intentions, or a model planner. A positive behavioral effect has not been observed and must not be inferred from deterministic tests.

## Gates and follow-on work

CPU regression: `python -m unittest discover -s tests -q` passed **113 tests in 56.307 seconds**. New assertions cover route provenance, absence of distant workbench objects, unchanged repeat inspection, choice/card parity, and material-gated Foundry making. A final focused rerun follows the field-name clarification. No owner-world database or production model was opened by the prototype.

Before expanding the architecture, run the separately authorized matched diagnostic pilot described in the architectural plan: production baseline versus this prototype; two fixtures, two counterbalanced repeats, 50 accepted decisions per arm (eight arms, 400 decisions). Preserve byte-identical disposable inputs, actual model requests and settings, action traces, latency and resource samples. Reserve 90 minutes including at least 15 minutes for restoration. The 50-decision prefix cannot establish an exploration result by itself: the earlier baseline first moved after decision 50. An inconclusive pilot needs a separately bounded 100-decision follow-up. The accelerated driver does not qualify asynchronous Internet Archive receipts, live Shared Sky, or visitor timeouts.

If the grounding hypothesis survives that pilot, next implement a rebuildable evidence index with retrieval receipts and source diversity, then expose all active intentions and real progress, then evaluate factual novelty signals in separate ablations. Rehearse additive migrations on verified private snapshots and keep all source records intact. A qualified candidate still requires longer matched behavioral trials and a separate production maintenance authorization.
