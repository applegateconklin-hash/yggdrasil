# YGG-046-06A integration source map

## Verified parents

- Accepted concurrent-world baseline: `codex/ygg-046-03-concurrent-worlds` at `a179d20f278f69a63c94c9e795197727c1baf883`.
- Independently accepted computing donor: `codex/ygg-046-05b-resident-computing` at `b6bf067f39feb0e317487e3b34385047c3e17caf`.
- Their verified common application ancestor is `639383b59543a0e009dcd7c1fe227d9757cb7358`.
- 06A source branch starts at 046-03 and merges the exact 05B donor. Merge base is the common ancestor. No 046-04 source or WATCHTOWER/Android change is included.

## 06A source namespaces

- `yggdrasil/world_types.py`: persisted and validated `WorldDefinitionV1`, capability projection and owner configuration defaults.
- `yggdrasil/ginnungagap.py`: deterministic Void/Frontier layout, world objects and seeded exterior features.
- `yggdrasil/migrations.py`, `store.py`: schema 18 persistence with Midgard migration behavior preserved.
- `yggdrasil/world_manager.py`: type/preset creation selection, validation, description and fresh-world preservation.
- `yggdrasil/welcome.py`: one-time versioned Ginnungagap welcome letter and copy variants.
- `yggdrasil/world.py`, `perception.py`, `actions.py`, `simulation.py`: world-definition-backed movement, perception, choices, map data and action integration.
- `yggdrasil/resident_computing.py`, `yggdrasil/process_world_workers.py`: simulation-derived principal, per-world persistent environment, narrow resident bridge and separately scoped mock owner gateway; authenticated process-worker pipe provisions digest-verified WASI assets and file-backed resource admission to explicitly enabled disposable laboratory worlds.
- `tools/ginnungagap/`: genuine end-to-end demonstration, dependency-free debug viewer and static viewer validator.
- `tests/test_ginnungagap.py`, updates to `tests/test_world_manager.py`, migration preservation tests, `tests/test_mimir_memory_gpu.py` and `tests/resident_compute/`: notebook behavior, preset, bounded MIMIR project continuity and resident-authored objectives, integrated Python, runtime-incarnation refusal, interrupted import, process-world separation, admission and snapshot failure qualification.

## Source not included

The branch does not include Codex A’s 046-04 administration UI changes, 046-02 UI work, Android source, Test Lab presentation, production service activation or real owner authentication. Runtime binaries, Rust toolchain and WASI build outputs stay ignored under the project-local development worktree.
