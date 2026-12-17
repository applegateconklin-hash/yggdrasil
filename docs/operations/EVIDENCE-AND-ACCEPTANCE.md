# Evidence and acceptance

Keep implementation, deterministic functional tests, real model behavioral evidence and production acceptance distinct. Overall verdicts are PASS, FAIL or BLOCKED only; PASS requires every mandatory gate in the assigned scope. An individual check can pass while the overall qualification remains blocked. Preserve negative and partial trial traces without relabeling them.

Record exact source branch/commit, fixture hashes, model digest/settings, action traces, request timing and token counts, resource observations, cutoffs, failures and protected-world verification. Raw prompts and resident records stay private. Publish sanitized evidence and SHA-256 manifests on an authorized development branch. Verify remote ref, ancestry and published blob bytes before reporting a full commit SHA. A local commit alone is not an external backup; never claim independent ARGUS review or owner acceptance on Codex's own authority.
