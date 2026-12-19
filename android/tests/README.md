# WATCHTOWER Android qualification

Use a disposable API 35 Android Emulator with Google APIs and a current WebView. The
fixtures require Python 3.12, the project's dependencies, Android platform tools and
OpenSSL. They bind only to Windows loopback and use a deterministic Ollama API fixture.
They never use the installed production world, private route or production inference.

1. Create a headless disposable emulator and install the signed release APK with `adb install`.
   The example scripts default to emulator serial `emulator-5568` and a separate ADB server
   on port 5041. Run on the checkout root and set `PYTHONPATH` to that checkout.
2. Generate a short-lived test CA and leaf certificate for `watchtower.fixture.ts.net`.
   Put a `subjectAltName` containing that exact DNS name on the leaf. On the disposable
   emulator only, map the host to `10.0.2.2` in the emulator hosts file. Configure the app to
   use `https://watchtower.fixture.ts.net:18443`. Confirm that Android rejects the untrusted
   fixture leaf. Then trust the test CA **only in the disposable emulator's system trust store**
   for the successful connection tests. Never add the fixture CA to owner devices.
3. Launch `python android/tests/host_fixture.py <new-fixture-directory> 18443 <leaf-cert> <leaf-key>`.
   This starts an isolated Windows backend, the real WATCHTOWER lifecycle helper and the
   HTTPS test proxy. The proxy deliberately disconnects one completed stop response and
   verifies that replay with the same request ID returns the original result.
4. Use `python android/tests/qualify.py --adb <adb.exe> --fixture <fixture-directory> --output <new-output-directory> pair history talk lifecycle_pair lifecycle fresh revoke`.
   If WebView omits the confirmation in its accessibility tree, open the private fixture
   screenshot and match the on-screen confirmation before approving. Screenshots with live
   fixture credentials are private. For upgrade testing, build a higher version code using the
   same signing key, install with `adb install -r`, and verify the selected server and grants
   survive. Confirm network recovery with Wi-Fi/cellular interrupted only inside the emulator.
5. Add a file named `exit` to the fixture directory for graceful fixture shutdown. Shut down
   the disposable emulator once evidence is collected.

To run the origin-policy checks, compile `ServerOrigin.java` with
`tests/ServerOriginTest.java` into a temporary directory using `javac -d <directory> ...`
and run `java -cp <directory> com.brokkr.watchtower.ServerOriginTest`.

For the JSONL share check, run `diagnostics_fixture.py` with the MIMIR checkout at
`7d10dd5aa683a729ce1b3df992276e7c16509df8` on the Python module path. It serves a disposable
diagnostics record at HTTPS port 18444 using the same fixture certificate. On the test
phone, use `diagnostics_acceptance.py pair` and verify the displayed fixture confirmation,
then run its `export` phase with that confirmation. The host fixture records a real
diagnostic event using a deterministic provider. Keep its confirmation screenshot private.

The repo stores sanitized screenshots, manifest and evidence hashes. Client qualification does
not stand in for a physical S24 Ultra test, Tailscale Android peer verification or live model
inference tests on the Windows host.
