# MIMIR Cognitive Correction 003 — Phase 1 CPU evidence

**Disposition:** CPU implementation verified; behavioral effect unqualified. No GPU trial or production activation was run.

## Changes under test

- `Simulation.prepare_decision` now supplies the same observation and action offers to live and controlled schedulers. Controlled mode advances an injected monotonic clock through ecology updates, movement arrival, activity completion, inference time, and the next due decision. It invokes the ordinary action validator and transaction path. The driver is serialized and stops after 50 accepted decisions by default (100 optional), with wall, simulated-time and cycle cutoffs.
- `activity_summary` gives bounded factual continuity: uninterrupted reflection count, last different action, local scene change, recent newly read subjects, and visible active intention progress. It does not change offers, identity, preferences, activity durations, or choice legality. The saturated last-12 reflection count is corrected.
- A separate read-only topical-overlap diagnostic flags clearly recurrent journal subjects even with different titles and wording. This lexical signal has false positives and false negatives; it is not injected into resident context.
- Habituation remains an unmerged, disabled experiment on `codex/mimir-habituation`. It was absent from the prior tested MIMIR candidate. No habituation state or toggle was enabled here.

## Deterministic checks

Commands: `python -m unittest tests.test_mimir_accelerated tests.test_mimir_themes tests.test_mimir_correction tests.test_mimir_qualification_tools -q` and `python -m unittest discover -s tests -q`.

The focused suite passed **19 tests in 13.140 seconds**. The full suite passed **111 tests in 53.749 seconds**. These checks cover a 50-action run, byte-identical input checkpoint copies and equal simulated traces under fixed inference latency, a 23-entry reflection run visible as 23 rather than 12, movement arrival before the next decision, reading receipt and intention progress, a malformed-output retry with one committed action, restart preservation, and distinct versus recurrent journal topics.

The deterministic fixtures inject 0–2 seconds of inference latency. Real model latency will vary, and virtual event ticks inherit that variation. The Archive worker is held in controlled mode; outbound Archive actions stop the driver with an explicit error until receipt handling is qualified. Shared Sky and live visitor connection timing are outside this CPU gate.

## Prepared GPU ablation, not launched

Compare production baseline, prior revised candidate, and this Phase 1 candidate in two paired 50-action runs each: six arms, **300 accepted decisions**. Historical local inference suggests 20–35 minutes of GPU work; reserve **60 minutes total**, including at least 15 minutes for restoration. Expected model residency is approximately 22–23 GiB VRAM. Before any separately authorized run, checkpoint and verify all owner worlds, record active selection and prior pause state, ensure one inference worker, use byte-identical disposable inputs, and enforce per-arm and overall cutoffs. Restore the exact prior production state on completion or error. The experiment does not authorize deployment or the 28-arm campaign.
