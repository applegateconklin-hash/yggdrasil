# MIMIR habituation matched CPU comparison

Disposition **BLOCKED for production behavioral qualification**. The candidate passed functional
regression tests and executed real autonomous actions in both arms. This pair did not reproduce
the repetitive behavior it was intended to compare during the measured windows.

Tested source `3d4254a6e36cd10860ae2fa87fbf943465d1b787`. The arms ran for 900 seconds each on
the same installed Qwen 27B weights in two separate CPU-only Ollama instances. Both started with
the same sealed disposable records and inference options. The fixture starts from a history of
repeated journal themes, reopened reading, and waiting. The measurement starts after the
fixture's final event. The model chose all measured actions without a visitor or action selection
scripts.

| Measured outcome | Signals disabled | Signals enabled |
|---|---:|---:|
| Accepted decisions | 4 | 4 |
| Action types | 2 | 3 |
| Distinct action and target choices | 4 | 4 |
| Longest consecutive run of one action type | 2 | 2 |
| Journals | 1 | 1 |
| Measured near-duplicate journal themes | 0 | 0 |
| Local books / subjects / new passages | 3 / 3 / 3 | 2 / 2 / 2 |
| Locations reached / practical completions / intention completions | 0 / 0 / 0 | 0 / 0 / 0 |
| Inference errors | 1 | 1 |

Both arms progressed through actual reading. The enabled arm chose one wait, which accounts for
the third action type. The observed journals offer no evidence of reduced thematic repetition.
The pair was too small to evaluate sustained projects or emergent hobbies. Operational tests
exercise the evidence and memory mechanism separately.

All 106 automated tests passed on rerun. An earlier run and isolated retries encountered a
Windows socket cancellation fixture error. The inference and fixture source were kept intact.
The installed worlds and the scheduled MIMIR comparison were untouched by this qualification.

| Private evidence | SHA-256 |
|---|---|
| Sealed disposable seed | `f945a19628745b71a21dc8108042ffde6b4eafe3b74d264000a84f5c8f736dd5` |
| Disabled action CSV | `287c2fb510357fc62a81f0a6845aa8946dbc978ad26c01dcb405cc1fc7916c98` |
| Enabled action CSV | `b0e987c64a43268a6e1916981bf566ceb9d64f138804e02c4e3605d72e68f72e` |
| Aggregate comparison JSON | `b9d6fae225b0819b6ae386fe5bfebf50b171489f695da944a02c82e6c06302d0` |
