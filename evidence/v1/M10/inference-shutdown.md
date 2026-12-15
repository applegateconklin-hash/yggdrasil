# M10 local inference shutdown and ecology cadence

Tested V1 runtime `16c26480462252649728a67fc1a0680133806e84` on Windows. Backend tree `69166ce2ad965046e16a93583aa9d1ab1f153e76`. Web tree `e3ef1b6565ca62059a6fdeb057df94c59080ad64`. All 85 automated tests passed in 32.964 seconds.

A disposable loopback server sent HTTP headers with `Connection: close` and a partial JSON body. Before the fix, cancelling after receipt of the headers left the inference worker blocked. The client now retains the socket used by the response body and interrupts that socket during shutdown. The connection has its own short deadline. Cancellation during that connection phase prevents transmission of the chat request.

## Normal and quiet ecology during a stalled response

Ran `python -m tools.ecology_transport_qualify` with the application’s Ollama HTTP client, a deterministic loopback server and no viewers. In each profile one generation request remained in flight throughout all 12 measured updates. The fixture had 46 animals in both worlds.

| Measure | Normal | Quiet |
| --- | ---: | ---: |
| Configured ecology interval | 0.5 s | 2 s |
| Observed median interval | 0.5124 s | 2.0085 s |
| Observed p95 interval | 0.5154 s | 2.0144 s |
| p95 ecology update time | 0.2451 ms | 0.4968 ms |
| Transitions preserved through shutdown | 63 | 178 |
| Model retention requested in the HTTP chat body | 2 minutes | 15 seconds |

The fixture saw the client disconnect on shutdown. SQLite integrity and foreign-key checks passed after reopening. Neither incomplete response committed an action. [Timing and persistence report](ecology-stalled-inference.json).

## Administrator shutdown and successful responses

A separate disposable backend received **Administrator → Stop simulation** through its authenticated local API while waiting for a partial response. The verified process exited gracefully in 0.234 seconds. The fixture observed the disconnect, a pre-existing memory remained readable, and the partial response committed no action. The database recorded the administrator request and a clean stop. [Administrator shutdown record](administrator-stalled-inference.json).

A second process verified the normal HTTP path. After two successful fixture responses, the world committed an awakening and a terminal inspection. The resident identity reopened after shutdown and SQLite integrity passed. [Successful HTTP response record](inference-success-after-shutdown-fix.json).

All three checks used separate loopback fixture endpoints. Vesper continued running on Genesis. The corrected runtime repeated the stalled-HTTP test with 68 normal and 188 quiet ecology transitions, preserving each count through shutdown. [Exact-candidate fixture](companion-ecology-http.json). The separate [real-model endurance run](companion-endurance.md) records completed decisions and request timeouts.
