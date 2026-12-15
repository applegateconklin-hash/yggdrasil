# M07/M10 Shared Sky audio and movement

Tested clean runtime `50a0dd2f28c731242bfdbf544ffa7ad8b54cf3ba`. Backend tree `69166ce2ad965046e16a93583aa9d1ab1f153e76`. Web tree `0ab14994c42509e27f0e2ece0925c98674ba1527`. All 85 automated tests passed in 35.704 seconds.

The audio check measured the actual Web Audio signal in installed Windows Chrome using an analyser on the application output. The probe routed its output through a zero-gain stage and Chrome ran muted. The test used a disposable world and deterministic cognition. It captured no desktop or system audio.

| Scenario | Observed result |
| --- | --- |
| Destination selected while the resident remains paused inside the Hearth | Before the fix, choosing Birch Crossing immediately raised the audio to 4.78 times the indoor level. With the fix, the signal remained at 0.96 times the indoor reference. |
| Resident leaves the Hearth and reaches Birch Crossing | The outdoor rain signal was 4.65 times the indoor level. Chrome scheduled ten footsteps during the journey and none after arrival. |
| Weather consistency | Switching to manual rain changed the visible map. The terminal, resident observation and ecology received the same rain conditions. |
| Volume and mute | Increasing the slider from 20 to 40 raised the measured signal by 1.92 times. The mute test measured zero output. Reload retained the volume preference and started with sound disabled. |

[Reproduced mismatch](sky-audio-before.json), [audio regression](sky-audio-after.json), [manual rain screenshot](sky-audio-rain.png).

The same clean revision retrieved a real public Zurich forecast, showed the weather source and civil time, and mapped twelve forecast points. Windows Chrome’s browser workflow and isolated WATCHTOWER HTTPS workflow also passed. Two 60-second panning runs measured a 6.1 ms p95 draw interval at desktop and touch-emulated sizes. The largest state delivery gap was 951.8 ms. [Public weather report](sky-provider-release.json), [browser report](sky-browser-release.json), [isolated WATCHTOWER report](sky-watchtower-release.json), [renderer timing](sky-render-release.json).

Vesper continued running on Genesis. The owner’s weather reference, physical listening and actual Android WATCHTOWER remain unverified. These isolated checks used public or synthetic inputs and kept private networking disabled.
