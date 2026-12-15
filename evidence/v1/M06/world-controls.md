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
