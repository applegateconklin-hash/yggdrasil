# YGG-PORTABLE-CORRESPONDENCE-045 qualification

Source baseline: `e9846460e37187408955fdf86c3dc4868b38fed1`. Engineering branch: `codex/portable-correspondence-045`. This release is a candidate only; it was not installed or activated in a resident world.

## Implementation

- Existing worlds without a correspondence setting continue to use `home_terminal`. World Manager can explicitly select `disabled`, `home_terminal`, or `portable` for a new profile or change the selected world's effective setting with an administrator event. The effective setting persists in world configuration and is included in profile provenance and World Manager export.
- Existing `mail_send`, `mail_reply`, and `mail_read` actions use the same mailbox and validation path. Portable offers and mailbox observations work at all resident locations. Disabled mode offers no resident correspondence action and refuses new owner delivery. Historical mail is retained.
- New-world welcome letters are version 2 and describe the selected mode. Existing version 1 letters and resident records are not rewritten or redelivered.
- Test Lab validates and hashes each arm's correspondence mode, applies it to an isolated copy of the matched fresh fixture, and records factual offer counts, messages, replies, location, first-contact decision, and refusal details. Mock Test Lab mailboxes remain within disposable arm databases. Action CSV/JSON retain the policy, offer, unread count, and location context.

## Checks

- Focused CPU: portable send/read at garden and library, disabled/home refusals, restart persistence, legacy letter integrity, versioned new letters, and identical fresh fixture hashes with separate arm mailboxes.
- Full CPU suite: see `evidence/qualification/portable-correspondence-045/full-cpu-final.log` for final result.
- Actual installed Chrome headless against disposable localhost servers: World Manager startup and effective policy controls rendered; a portable saved profile persisted; Test Lab imported, saved, and ran a two-arm mock comparison (3 accepted decisions per arm, no GPU). Screenshots and sanitized reports are in `evidence/qualification/portable-correspondence-045/`.
- The first full-suite run exposed an uninitialized proposal in newly added refusal tracing. It was corrected and the affected retry/error tests passed. One initial browser script expected the old welcome-letter version for a new world; the expectation was updated to version 2. These failed attempts are retained privately under `evidence/runs/private/`.

Mock results prove functional wiring only. They do not show whether portable access changes a resident's voluntary correspondence. No GPU inference or behavioral qualification was performed. Production deployment and any change to Vesper require separate owner approval.
