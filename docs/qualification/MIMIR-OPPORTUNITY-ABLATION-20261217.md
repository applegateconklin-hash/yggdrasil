# Opportunity projection ablation preflight — December 17, 2026

**Disposition:** same-source CPU preflight measured; behavioral GPU qualification not started.

The ablation uses the same `Simulation`, action offers, model prompts, validator, store and inference configuration. The sole switch is `opportunities_enabled`: off omits the added `opportunities` observation field, on includes it. The original production release remains a separate historical reference. A deterministic fixture check found all other parsed observation fields identical and the same offered action IDs. Every local action kind is represented; the exemplar for larger kinds is selected by a stable actor/place/action hash rather than offer insertion order. All routes, material recipes and planting actions remain represented. This avoids a first-book and first-recipe sampling artifact but does not rule out model attention effects from added or ordered text. Those require paired behavioral evidence.

## Actual prompt-token measurement

`python -m tools.mimir_opportunity_tokens` submitted the two otherwise identical synthetic Hearth prompts to an isolated, CPU-only installed `qwen3.8:27b` through Ollama 0.40.23. The process reported CPU compute devices and `size_vram=0`. The probe used `num_ctx=4096`, temperature 0.65, `think=false`, the same structured schema and system instruction, and `num_predict=1` solely to avoid generating a long action. It did not select a resident action or open an owner world.

| Input | Actual `prompt_eval_count` | Observation bytes |
| --- | ---: | ---: |
| Projection off | 1,460 | 4,262 |
| Projection on | 1,674 | 5,208 |
| Difference | **214** | **946** |

The fixture offered 32 actions. The 214-token increase is an actual Qwen prompt evaluation count for this fixture, not a guarantee for every location or catalog state. Both inputs fit beneath the 4,096-token context limit; production output allowance remains 640. The first probe returned these measurements but exited with a Windows temporary-log cleanup error after inference completed. The tool now waits for its isolated process to exit before cleanup; this correction has not been rerun through Qwen. Automatic approval review rejected removal of the leftover synthetic temporary directory outside the workspace, so it remains at `C:/Users/d1g1t/AppData/Local/Temp/ygg-mimir-cpu-tokens-igtaj8tq`. It contains only the disposable fixture and probe log.

## Next gate

The final focused CPU suite passed **23 tests in 18.896 seconds**: `python -m unittest tests.test_mimir_correction tests.test_mimir_accelerated tests.test_mimir_themes tests.test_mimir_qualification_tools -q`. The earlier full 113-test suite passed before the ablation toggle and sampling clarification; it is not presented as a post-change full-suite result. A future GPU comparison must use byte-identical disposable checkpoints, the same source commit in both arms, a single changed boolean, matched actual `/api/chat` options, and counterbalanced order. Record both offered action IDs and displayed cards to detect attention effects. No GPU arm or production activation is authorized by this preflight.
