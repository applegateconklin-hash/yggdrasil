# Rendering and state delivery on the M10 candidate

Headless Windows Chrome panned the actual world for 60 seconds at each of two viewport sizes. The 390 × 844 viewport used Chrome touch emulation. The backend used deterministic cognition. [Structured timing](companion-render-pacing.json).

| Measurement | Windows desktop viewport | Windows touch emulation |
| --- | ---: | ---: |
| Measured duration | 60.054 s | 60.027 s |
| Panning gestures and newly fetched chunks | 23 and 57 | 23 and 57 |
| p95 draw callback interval | 6.2 ms | 6.2 ms |
| p95 work per draw callback | 1.4 ms | 1.5 ms |
| p95 gap between completed state updates | 909.2 ms | 910.0 ms |
| Largest decoded snapshot | 12,539 bytes | 13,425 bytes |
| Ecology transitions | 502 | 468 |
| Browser page errors | 0 | 0 |

Draw callback timing comes from Chrome's animation scheduler. Displayed frames and Android performance require measurements on the relevant devices.
