# MIMIR cognitive workspace 005 — isolated implementation candidate

**Status:** deterministic engineering candidate. No production migration, GPU trial, or behavioral effectiveness claim.

The workspace remains one model decision call with the ordinary action validator. Each optional section reads committed world records and has an independent per-world switch under administrator configuration `cognitive`: `memory`, `working`, `procedural`, `curiosity`, `interests`, `intentions`, and `learning`. Missing keys are false. Existing and fresh worlds therefore retain the prior behavior unless an administrator explicitly enables a section. The separate opportunity-projection switch is unchanged.

## Contracts

- Schema 13 adds `cognitive_memory_index` and `intention_steps`; schema 14 adds `cognitive_exposures`; schema 15 adds optional links between steps of one intention. Both indexes derive from original memories or witnessed events and have explicit rebuild functions. Project steps are resident-authored primary records linked to an existing intention. The database file supplies world identity; every index, exposure and step row is resident-scoped.
- Indexed memory preserves source event, category, and basis. Retrieval ranks cue matches and simulated-time recency, limits journals to one item, diversifies categories, and suppresses near-duplicate excerpts **only in context**. Episodic and acquired-knowledge excerpts appear separately. No journal or interpretation is deleted or promoted into an objective world fact.
- Working memory reports current activity and place. Procedural memory gives recent committed choice/outcome receipts. Curiosity reports repeated outcomes, unchanged catalog/passage receipts, idle repetition, conservative lexical journal-topic overlap, and counts of offered action categories absent from the recent sample. It does not assign a boredom emotion or forbid a choice.
- Observed engagement counts voluntary actions over 2-hour, 1-day, and 7-day simulated windows from the persisted exposure index. It remains separate from the resident-authored identity and interests. Reading counts only pages with new reading receipts.
- Intentions retain existing authoring and status actions. When the intentions switch is enabled, a resident can add, update, complete, or abandon a step and link it to an earlier step as an optional prerequisite. The prerequisite's recorded status is visible but never forces execution order. Completion requires a previously observed evidence event; a step linked to an offered action additionally requires a matching committed action. Step status remains an authored claim. No scheduler executes steps.
- Learning lists actually encountered local pages, completed practical actions, and resident-linked applications where a book-linked intention cites a practical action. Reading never grants an action or material. Future museums, social activities, music, engineering, manufacturing, and world requests can use the existing offered-action and event-receipt contracts; this candidate does not create those capabilities.

## Context and limits

The derived workspace is capped at 2,400 UTF-8 bytes before observation encoding. If the overall observation reaches its existing size cap, derived examples are removed before legal action IDs and pending messages. Optional diagnostics report section sizes and sourced memory counts without storing private model reasoning. The production inference profile remains 4,096 context and 640 output tokens. Actual model token use and attention effects still require a later authorized GPU ablation.

The event scan for journal-topic overlap and procedural examples is capped at 256 recent witnessed resident actions per decision. Seven-day counts instead use the complete, rebuildable exposure index within that simulated-time window; a 10,000-event fixture verifies this beyond the 256-event sample. The conservative journal overlap can miss paraphrases or flag coincidental shared words. Neither signal edits preferences or picks an action.

## Qualification and activation gates

Deterministic tests cover independent default-off switches, source-linked retrieval, journal deduplication, voluntary project-step evidence, restart, additive staged migration, unchanged original records, offered-action preservation, frame bounds, and 10,000-event frame assembly under 100 ms. The full CPU suite must pass before any staged owner-world rehearsal.

Next, rehearse schema 12→15 on verified private copies of Vesper, Kael, Wren, and every selected world. Compare original table rows, identity, journals, books, reading progress, artifacts, relationships, and events before and after; rebuild both derived indexes and verify their counts and source links. Retain the pre-migration snapshots and candidate database separately. If activation later fails, restore the previous runtime with its corresponding schema-12 snapshot, while preserving any newer schema-15 records for reconciliation. Never overwrite a live world with an older snapshot.

Behavioral qualification is separate: small matched GPU on/off ablations per section, then an integrated run only if the individual results justify it. Use byte-identical disposable checkpoints, identical actual Qwen digest/settings, counterbalanced order, accepted-decision targets, action and context traces, hard cutoffs, and restoration margin. The blocked CPU-only Qwen campaign at `fca84f1` is not evidence of behavioral improvement. No GPU campaign or production deployment is authorized by this implementation.
