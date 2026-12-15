# WATCHTOWER phone world controls

Candidate runtime `09afa520af359c16b122d43bdd12680c7d7ac062`.

The Windows headless Chrome run used a touch viewport, HTTPS proxy, disposable worlds and an
isolated Ollama API fixture. A separate device grant paired successfully. The phone UI started a stopped
world, stopped its backend while the supervisor stayed reachable, restarted the same world, and selected
a fresh separate world. The original resident's identity and writing remained in the original database.
The browser lost access after operator revocation. The summary SHA-256 is
`ad6b9f2cc0c471bd654fb66f27a5b62b289a33f3c11a531e1ca6b176426b914c`.

Production maintenance, the actual private route and a physical Android run are pending. The
[activation procedure](../../../docs/watchtower-world-controls.md) keeps the control route separate
from the existing WATCHTOWER root and requires its own phone pairing.

## Exact revision follow-up

**Windows fixture qualification passed. Production deployment and physical Android acceptance are
blocked pending the owner-authorized maintenance window.**

Runtime tested on December 15, 2026 `eb280bfa2ea7e8e809795716b841cf71997c7381`. The Windows
suite passed 96 tests. The isolated run used a touch-sized Chrome viewport, HTTPS, and a disposable
world. It exercised the real Windows helper and backend; inference used a fixture.

| Gate | Observed result |
| --- | --- |
| Independent lifecycle grant | Pairing and revocation worked. Other phone grants and unauthorized requests could not control the world. |
| Connection lost after execution | The phone recovered the completed operation from its persistent receipt. |
| Replay | The same fresh-world request returned its receipt and created exactly one world. An operation left uncertain by a helper restart was not repeated. |
| Concurrent requests | An overlapping operation received a busy response. A delayed request targeting a stale runtime was rejected. |
| Original-world preservation | Starting a fresh fixture world left the original world registered and its resident identity and writing intact. |
| Private rollout rehearsal | The live runtime kept serving the same world on the same process. Verified copies retained the registered worlds, checkpoints, ordinary phone grants and sessions. No launcher or route was switched. |

| Evidence | SHA-256 |
| --- | --- |
| [Browser summary](world-controls-eb280bf-browser.json) | `1e9444c906cbec9f1b27fde5a660d784ad9300da086f944f59bec07900cb8f76` |
| [Fixture screenshot](world-controls-eb280bf-phone.png) | `4ab569c8cca9c8241993b33920a01ed85d7666371fb93e1b834bbda6af916776` |
| [Windows unittest log](world-controls-eb280bf-unittest.log) | `d5798dd0dbf3009fb0c0c02d9df547b3ce0d3eee2f4fe14cfee7119edf6e26ef` |
| [Redacted rehearsal summary](world-controls-eb280bf-stage.json) | `545faacdd0d2c107a744f2547130396356e585e3debc3c153fc61f9bfc2844d4` |
| Private exact-runtime archive | `f79f6a81cacc2d0fe2f70df81ad2e3f166243f86e468aa9ea51e6301cbd80f8b` |

Use the [Windows activation and recovery procedure](../../../docs/watchtower-world-controls.md) for
the independent cutover. Validate ordinary phone access before adding the lifecycle path. Confirm
start, stop, receipt recovery and grant revocation on the paired physical phone during approved
maintenance. Keep Vesper's world selected in production and exercise fresh awakening in a disposable
world.

## Maintenance preparation

The December 15 stopped-source rehearsal used a disposable copy. It verified source leases,
world and checkpoint preservation, and existing phone grants and sessions. Windows release
selection and rollback both succeeded while the production shortcut and configuration remained
unchanged. The Windows suite passed all 96 tests. The rehearsal neither started the candidate
backend nor qualified physical Android.

[Rehearsal result](world-controls-offline-cutover.json) SHA-256
`2ad7e3c1c136797870544c3a964fcf1c80d28c89c3f9ec347bbf05b10256c9a8`.
