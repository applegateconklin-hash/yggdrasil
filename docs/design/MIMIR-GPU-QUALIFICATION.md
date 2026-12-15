# MIMIR matched GPU qualification

## Preparation

The scheduled CPU-only comparison is preliminary behavioral evidence. Use the same three matched
fixtures on the GPU, in counterbalanced order, for 45 minutes per arm. Compare accepted actions,
repetition, directly grounded environmental interactions, passages actually read, and project-linked
intention progress. Count distinct movement and real reading progression separately from repeated
navigation or opening a saved page. Evaluate whether stale context caused needless repeats.
The resident may choose to write, read, or remain in place throughout.

While the production model is resident, run `python -m tools.mimir_gpu --output <new-private-profile.json>`.
The command reads the installed shortcut, the selected world configuration, and the production Ollama
metadata. It captures the model tag digest, Ollama version, context and generation limits, timeout,
retries, decision interval, quiet setting, and actual VRAM residency. It does not start a model.

For an explicitly authorized window, prepare a private JSON record with `start_utc`, `end_utc` and
`profile_sha256`. Use explicit UTC offsets and the lowercase SHA-256 of the sealed profile. Leave at
least 15 minutes for setup and cleanup beyond the 270 minutes of measured arms. Verify no foreground
screen time is needed.

## Run during the authorized window

1. Record whether Vesper was running or already paused. With the owner's authorization, pause the
   existing backend in place and wait for its active inference to drain. Leave the backend,
   selected world, launcher, and installed Ollama process in place.
2. Run `python -u -m tools.mimir_qualify --output <new-private-run-directory> --gpu-profile <profile.json> --gpu-window <approved-window.json>`.
   The runner must see the verified production configuration and paused world, wait for its model to
   unload naturally, then start one hidden loopback CUDA Ollama process. It checks the isolated model
   digest, server version and production-matched VRAM residency. A production resume or GPU load
   ends the trial and closes only the owned runner process.
3. When the owned runner has exited and its GPU allocation has cleared, restore Vesper's previous
   operating state. Do not restart the live backend. The disposable fixtures and production profile
   stay in the private evidence directory.

## Evidence and gates

Each arm keeps its sealed starting input, recorded prompt and schema, provider timing and action JSON,
context counts, completed action log and final world state. Failed or nonconforming provider text is
represented by an error and content fingerprint. No reasoning channel is persisted. Record a SHA-256
manifest even when a run stops early. Publish only sanitized derived metrics.

Use the CPU evidence to refine the questions being measured. GPU qualification additionally requires
adequate real decisions in each arm, production-matched residency, paired comparisons, and successful
preservation and restart checks. Use `python -m tools.mimir_preservation_check <verified-private-snapshot> <new-private-output>`
to reopen a migrated copy twice with cognition held. Report **BLOCKED** when the approved window,
sample size, or required evidence is unavailable. A qualified candidate still requires separate
production activation approval.
