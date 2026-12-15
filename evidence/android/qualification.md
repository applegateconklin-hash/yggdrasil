# WATCHTOWER Android qualification

**APK delivery PASS. Full qualification BLOCKED pending physical Samsung Galaxy S24 Ultra
acceptance over the owner's existing Tailscale connection.**

The tested Android release is 1.0.2, version code 3, package `com.brokkr.watchtower`, from source
`44c9c821e1912f023d3911f056f53a0dd6d32a1e`. The package requires Android 8.0 (API 26) or newer
and targets Android 15 (API 35). Emulator qualification used Android 15, x86_64, WebView
124.0.6367.219, and a 1080 × 2340 portrait display. Other Android versions and the physical
Samsung device are still unverified.

The release is signed with the retained project RSA certificate using APK signature schemes v2
and v3. Apksigner and Zipalign verification passed. Owner-only delivery was verified against the
local SHA-256. The APK and the private signing key are kept outside this public repository.

- APK SHA-256 `b7ec5f8eebd3b3486e4929cae45a91ddc0dac5dec529b8a47691b007e77339cc`
- Signing certificate SHA-256 `e23c2142876f59d7d816d76bd0581ebe3a47819398311be2edd89d3b0a30d00f`

## Observed

| Gate | Result |
| --- | --- |
| Installation and upgrade | The release installed and launched on the emulator. Same-signer upgrades through 1.0.2 preserved the configured address and unexpired device grants. |
| Transport and permissions | Android rejected the untrusted HTTPS fixture certificate. The test CA was added only to the disposable emulator's system trust store. The package requests Internet and network-state access. |
| Live world and history | A separately paired Observer grant showed a real disposable world's map, resident, activity, world events, and the body of a fixture journal. |
| Conversation and layout | A Visitor grant sent a real persisted message. Portrait, landscape, keyboard input, and home-screen backgrounding and restoration were exercised. |
| Android sharing | The OS share sheet exposed the real CSV export. The staged file contained the fixture's actual action rows. The OS also shared an actual JSONL decision record from the independent disposable MIMIR runtime. |
| Lifecycle and recovery | The separate lifecycle grant stopped the world. The proxy dropped the completed stop response. The app retained the grant and recovered the original receipt after a forced restart; replay returned the prior result. The phone started the same original world on a new backend process. |
| Network interruption | A connection fault on the disposable emulator exposed the offline state. After the connection was restored, the Android Reconnect button reached the same world with its existing grant. |
| Fresh awakening and revocation | An unchecked confirmation did not change the selected world. An explicit confirmation selected a different world and left the original resident and journal intact. The lifecycle interface withdrew operations after revocation. |
| Automated results | All 21 origin assertions and all 10 WATCHTOWER host authorization tests passed. |

The JSONL fixture ran MIMIR qualification source
`7d10dd5aa683a729ce1b3df992276e7c16509df8` independently, with a deterministic provider.
The lifecycle fixture used the actual WATCHTOWER runtime from
`eb280bfa2ea7e8e809795716b841cf71997c7381` and a deterministic provider. One software-rendered
emulator rotation stalled in Android's hardware renderer before recovering. The subsequent
landscape interaction and screenshot passed. Physical orientation and performance are still
pending. Vesper's production world and its maintenance windows were outside this qualification.
Pause and resume remain on the Windows Administrator surface with the existing host grants.

[Machine-readable results](results.json) · [Screenshot and log hashes](evidence-sha256.txt) ·
[Build, installation and rollback instructions](../../android/README.md)
