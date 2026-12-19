# YGGDRASIL WATCHTOWER for Android

WATCHTOWER is a standalone Android client for the private Windows-hosted YGGDRASIL world. It
uses the server's existing observer, visitor, archive, and separate world-control grants.
The app has no bundled server address, world, Ollama model, credential or pairing code.

## Install on Samsung

1. Download the signed APK from the private delivery link. Open it in **My Files → Downloads**
   or tap the completed download. If Samsung asks for permission, allow **Install unknown apps**
   for the app that opened the APK, complete installation, then turn that permission off.
   Organization-managed devices and Samsung Auto Blocker may apply additional installation policy.
2. Open **WATCHTOWER** and keep Tailscale connected. Tap **Set server** and enter the complete
   private HTTPS address used by WATCHTOWER, including its custom port if configured. The address
   must be a Tailscale HTTPS machine name ending in `.ts.net`.
3. On Windows, open **Administrator → WATCHTOWER devices** and create an ordinary device code
   with the grants that the phone needs. For example, select **Read the Personal Archive** for
   history, journals, and action export, and **Enter as a visitor** for conversation.
   Enter the code and a phone label in WATCHTOWER, then approve the same confirmation on Windows.
   An existing Chrome grant stays valid. The app uses its own WebView storage and pairs separately.
4. **World** shows the current map, resident, location and activity. **Talk** requests the
   existing Visitor view. Enter the world there and approach the inhabitant to speak.
   **History** opens the activity feed on integrated Midgard, or the Events panel on older supported hosts. Personal Archive and Creations remain available
   in the same world interface. Selecting an export offered by the server opens the Android share
   sheet for the authorized CSV or JSONL. The app stages that file in private cache and grants the
   recipient read access only after selection.
5. Open **Controls** for the independent Windows lifecycle service. Pair it separately with a
   short-lived Windows host-control code and verify the phone confirmation. The controls page
   stays reachable when the simulation has stopped if the PC, Tailscale, and host helper are
   running. Tap **Reconnect** after Tailscale comes back. Use **Check last request** after an interrupted operation. Fresh awakening asks
   for a new world label and an explicit confirmation and retains the original world.

This app requires the [private WATCHTOWER HTTPS route](../docs/watchtower.md). The
[world controls host procedure](../docs/watchtower-world-controls.md) describes pairing,
revocation and recovery. On a host without the lifecycle mount, the Controls shortcut reports that
the route is unavailable. Pause and resume remain on the Windows Administrator screen in the
current host release. The APK honors future server-provided authorized controls and exports.
Decision diagnostics are available only on a host release that implements and authorizes them.

## Build and verify on Windows

Install a portable JDK 21 and the [Android SDK command-line tools](https://developer.android.com/tools). Use platform **android-35**, build tools
**35.0.0**, and current platform tools for adb. Build uses the SDK's AAPT2, D8, Zipalign and
Apksigner. There is no Gradle or dynamic application dependency. Keep the signing key and its
password separate from the checkout. Reuse that signing key for every upgrade. The build
requires the key password in the process environment as `WATCHTOWER_SIGNING_PASSWORD`.

```powershell
./android/build.ps1 -Jdk <jdk-directory> -Sdk <android-sdk-directory> -Keystore <private-key.p12>
```

The command writes a signed APK and its SHA-256 sidecar to `android/out`. The manifest uses
package `com.brokkr.watchtower`, target API 35 and minimum API 26. The V1 package was exercised on
Android 15, API 35. Minimum SDK describes the install range; it does not establish physical
compatibility with every supported Android release. Verify the package with
`apksigner verify --verbose --print-certs <apk>` and the file with
`Get-FileHash -Algorithm SHA256 <apk>`.

For an upgrade, install a same-signer APK with a higher version code over the existing app.
The server address and unexpired sessions stay in the app. To roll back while preserving app
storage, issue the prior Android client source as a new, higher-version build using the same
signer. Avoid uninstalling for routine rollback. If uninstalling is necessary, Android clears app
configuration and sessions, so pair the app again and revoke its superseded grants from Windows.
World data stays on Windows.

## Disposable qualification

See [Android qualification instructions](tests/README.md). The emulator uses a private fixture
host and locally generated test CA; release APKs use normal Android HTTPS trust and reject invalid
certificates. No physical phone should install the fixture CA.

## 046-01 compile-only integration check

`./android/build.ps1 -CompileOnly -Sdk <existing-sdk> -Jdk <existing-jdk>` compiles resources,
Java and DEX into an explicitly unsigned APK without reading a signing key. This is not an installable
release or upgrade. Package identity and release signing behavior remain unchanged when CompileOnly
is omitted. `node android/tests/navigation.mjs` checks the old/new host navigation adapter using a
synthetic DOM; it is not emulator or physical-device evidence. No push notifications are implemented.
