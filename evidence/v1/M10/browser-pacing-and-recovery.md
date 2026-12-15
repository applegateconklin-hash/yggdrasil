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

During the real Ollama Archive continuation, two headless Chrome observers stayed connected while GPT-OSS generated on the isolated CPU endpoint. One hundred local state reads in that interval took at most 28.078 ms, with a p95 of 25.051 ms. The largest decoded observer snapshot was 19,495 bytes and neither viewer reported page errors. [Timing report](real-inference-state-timing.json).

## Windows conversation recovery

Ran `python -m tools.browser_qualify --headed` in a visible Windows Chrome window at clean revision `2de4961771d6cbcb27136262379d5f32b607bdae`. The suite verified transcript resizing and scroll retention, one-send Enter behavior, Shift+Enter line breaks, IME protection and a neutral return to Observer after farewell.

The composer grew to fit a multiline draft and kept it through resizing, collapse and a temporary backend connection loss. The recovery test forwarded a message to the backend and deliberately dropped the successful reply to Chrome. Chrome showed that delivery was unconfirmed and retained the draft. A second click retried the same request ID, reported delivery and cleared the composer. The durable transcript held exactly one copy. [Visible Windows browser report](conversation-recovery-windows.json), [delivery recovery screenshot](conversation-retry-windows.png).

The owner’s Genesis process continued running. The browser tests used separate loopback backends with private networking disabled. Actual Android remains pending. The later [real-model interaction](real-model-interaction.md) and [endurance](cpu-endurance.md) reports record the V1 inference checks.

## Chromium composition and paired Foundry restart

Re-ran both browser suites on the clean checkout at `39bed2a0dc6da33fea0b67cbf058aa29efc50d73`. The runtime trees match the [CPU endurance revision](cpu-endurance.md). All 86 automated tests also passed on Windows in 36.162 seconds.

- Installed headless Windows Chrome opened a composition session in the real composer. A trusted Enter event arrived with composition still active and sent nothing. Chromium committed the selected text. An ordinary Enter then saved exactly one multiline message with the composed character. The scenario exercises the browser input engine through the DevTools Protocol. Physical OS input methods remain a separate device check. [Protocol definitions](https://raw.githubusercontent.com/ChromeDevTools/devtools-protocol/master/pdl/domains/Input.pdl), [report](browser-ime.json), [delivered message](browser-ime-delivered.png).
- The paired touch-emulated Chrome client kept its draft when resized from 390 × 844 to 844 × 390, sent it with the visible touch control, and recorded the same multiline text. This used the isolated HTTPS listener.
- A Windows Administrator delivered 100 pieces of Lumber. The paired Foundry client delivered 30 pieces of Copper with a note. **Restart simulation** closed the first scheduler and reopened the same world with a different runtime ID. Both clients then returned the exact pre-restart inventory, delivery receipts and history through their respective permissions. Paired access survived restart, remote World Manager stayed denied and the Windows owner revoked the grant afterward. [HTTPS report](watchtower-foundry-restart.json), [paired stock after restart](mobile-foundry-after-restart.png).
- Two further runs at clean tool revision `11033f4a3d51ad82e9817c3df9b319fdfa0c99ff` verified the paired client's automatic reload after restart. They also verified the foreground mail notice, the unread count, deduplication after reloading, and the read acknowledgment. An earlier harness reload raced the app's automatic reload. Waiting on the app's navigation resolved the race. The same tests still denied remote world management and revoked the paired grant. [Automatic reconnect and notice report](watchtower-auto-reconnect.json).
