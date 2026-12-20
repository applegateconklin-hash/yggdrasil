# Prospective memory (YGG-047)

Prospective memory is optional and disabled on existing worlds. It lets a resident explicitly save something they may want to do later, encounter a relevant reminder, and still choose any legal action. A reminder does not mark an unfinished task, impose a deadline, select an action, or change the order of available actions. The resident may ignore, revise, defer, abandon, complete or revisit an idea. No existing journal is converted into an intention during migration.

## Enable or disable

On a schema-19 staged world, Administrator → **Prospective memory** toggles the feature. The local Administrator configuration API accepts `{"prospective_memory":true}` or `false`. Disabling stops new prospective recall and co-authored structured intention output; the existing records and XLSX history remain intact. No local model call is needed to toggle it. Keep it disabled on existing residents until an owner-authorized integration and behavioral trial.

## Resident authorship and recall

The existing `intent_start` action can create a prospective record when enabled. Selected ordinary actions may also carry an optional explicit `prospective` object; a `reflect` entry must contain the same authored wording. Curiosity, hypothetical thoughts, and unstructured journals remain their original records. The source event, world, resident, wording and trigger are retained. Revisions append history rather than replacing the original statement. Completion requires a later observed performed action or world event ID; the resident still makes the status choice. A supporting event is evidence of an action, not proof that every detail of an intended outcome was achieved.

Recall compares resident-authored wording and optional trigger text with current location, activity, recent observed events and scene. A small lexical normalizer handles inflection. At most two records enter an observation. An exposure has a one-world-hour cooldown; a long-term idea can reappear at most once per world day without a direct match. Resident-specified future ticks can make a deferred idea eligible again without automatically resuming it. More than 128 active prospective intentions require review before adding another. The model receives neutral, attributed wording. Semantic similarity beyond the lexical and long-term paths remains a limitation for live-model qualification.

Every future decision with the feature enabled stores candidate eligibility, selection, exclusion reason, serialized-request inclusion, selected action and matching terms in `prospective_retrievals`. `prospective_revisions` records voluntary changes and evidence links. Retained optional diagnostics also include the prospective audit and ordinary memory source event IDs that entered the serialized request. These observations establish availability and sequence, not causal influence. The XLSX export includes nine focused prospective sheets plus all source tables. Earlier decisions with no retrieval records remain unknown.

## Migration and recovery

Schema 19 adds only prospective tables and a migration-ledger entry. Existing MIMIR intentions remain unchanged; none are promoted retrospectively. Startup verifies the schema and never migrates in place. Copy an existing schema-18 world with `tools.preserve baseline`, then run `tools.preserve upgrade` on a separate verified copy. Preserve the original runtime and schema-18 snapshot. The established release-switch procedure selects a distinct runtime/database pair only after paused-world checks. For rollback, stop and seal the candidate first; if it contains newer resident events, retain both worlds for reconciliation before selecting the prior pair. A schema-19 database cannot be opened by the prior schema-18 release.

The installed 046.07a-history.2 release and live Sable/Vesper databases are outside YGG-047 development. Production installation, enablement and live-model behavior trials need separate owner authorization.
