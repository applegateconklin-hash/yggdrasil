# Concurrent Observer and Visitor controls

Two independent contexts in installed Windows Chrome opened the live fixture world. The Visitor entered at the South Gate. Each client sampled state 100 times, and the Visitor made 100 validated avatar moves. Sampling overlapped for 7.178 seconds. The backend made one HTTP inference request to a disposable loopback fixture that held a partial response open during the whole measurement. Real Qwen inference was measured separately. [Structured results](companion-control-latency.json).

| Operation | Samples | p95 | Maximum |
| --- | ---: | ---: | ---: |
| Observer state | 100 | 4.5 ms | 5.8 ms |
| Visitor state | 100 | 4.3 ms | 5.2 ms |
| Acknowledged movement with actual position change | 100 | 5.9 ms | 18.3 ms |

Measurements cover loopback fetch, response decoding and validation in headless desktop Chrome. There were no page errors. Ecology recorded 93 transitions while inference was busy. Administrator shutdown closed the stalled socket and recorded the final stop in 62.0 ms. The incomplete inference response added no action. SQLite integrity passed.

The first instrumentation attempt invoked the simulation stop method while the HTTP listener could still serve requests. The final run used the normal Administrator shutdown endpoint before closing the store. A second harness attempt exposed the movement endpoint's existing 36 ms input rate limit when samples caught up after a delayed tick. The final run issued inputs sequentially with 65 ms between iterations.
