# M10 browser pacing and conversation recovery

The browser and renderer runs used disposable worlds, installed Windows Chrome, and deterministic cognition. Both used the runtime from `2afd8f513294b37966721dec6cb6356b8d4d6f65`. The backend, web and desktop launcher were identical across the tested tool and documentation commits.

## Village and woodland panning

Ran `python -m tools.render_qualify` at clean revision `40ed7c268dee978a1ce7ae65a746258081c646f0`. Chrome received mouse drags at desktop size and emulated touch gestures at a 390 × 844 viewport. Each run lasted at least 60 seconds, visited new terrain chunks and kept streaming snapshots while the ecology advanced.

| Measure | Desktop | Touch emulation |
| --- | ---: | ---: |
| Measured seconds | 60.036 | 60.038 |
| Renderer draw callbacks per second | 165.00 | 165.01 |
| p95 interval between draws | 6.2 ms | 6.1 ms |
| p95 time inside the draw callback | 1.1 ms | 1.1 ms |
| Estimated missed draws against the blank-page cadence | 0 | 0 |
| New terrain chunks | 56 | 57 |
| Largest gap between state responses | 909.4 ms | 980.9 ms |
| Largest decoded state snapshot | 13,039 bytes | 13,813 bytes |
| Ecology transitions | 539 | 552 |
| Peak ecology update | 0.62 ms | 0.80 ms |

These are headless Chrome renderer callbacks on Windows. Physical display presentation and performance on an Android handset remain unverified. [Complete timing report](render-pacing.json).

## Windows conversation recovery

Ran `python -m tools.browser_qualify --headed` in a visible Windows Chrome window at clean revision `2de4961771d6cbcb27136262379d5f32b607bdae`. The suite verified transcript resizing and scroll retention, one-send Enter behavior, Shift+Enter line breaks, IME protection and a neutral return to Observer after farewell.

The composer grew to fit a multiline draft and kept it through resizing, collapse and a temporary backend connection loss. The recovery test forwarded a message to the backend and deliberately dropped the successful reply to Chrome. Chrome showed that delivery was unconfirmed and retained the draft. A second click retried the same request ID, reported delivery and cleared the composer. The durable transcript held exactly one copy. [Visible Windows browser report](conversation-recovery-windows.json), [delivery recovery screenshot](conversation-retry-windows.png).

The owner’s Genesis process continued running. The browser tests used separate loopback backends with private networking disabled. Actual Android transport and the V1 real-model interaction and endurance checks remain pending.
