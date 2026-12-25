# YGG-049 isolated Test Lab API 4 deployment

**Disposition: PASS for isolated, non-inference deployment.** The experiment itself remains unstarted. This report records the 2026-12-25 Windows deployment from reviewed source `60047ee0eaf89146b766304e999156a1b606e053`, following [the recovery plan](TEST-LAB-INTEGRATION-RECOVERY.md). The report commit is documentation only; the API 4 executable source is the exact packaged source commit, not this report commit.

## Selection and preservation

| Item | Existing | Isolated deployment |
| --- | --- | --- |
| API/source | API 3, package version `046.07a`, `6114e50261c0c3e30919eb345a09d9f54738ab8a` | API 4, package version `049.test-lab-api4`, `60047ee0eaf89146b766304e999156a1b606e053` |
| Process/port at final check | PID 23692, `127.0.0.1:18765` | PID 59832, `127.0.0.1:18865` |
| Source | `D:\YGGDRASIL\data\release-recovery\046-07a-production-20261220-083338\YGGDRASIL-046.07a-6114e50261c0` | `D:\YGGDRASIL\data\qualification\test-lab-api4-049\source\YGGDRASIL-049.test-lab-api4-60047ee0eaf8` |
| Data | `C:\Users\d1g1t\AppData\Local\YGGDRASIL\TestLab\data` | `C:\Users\d1g1t\AppData\Local\YGGDRASIL\TestLabAPI4-60047ee\data` |
| Isolated Ollama port | 18766 | 18866; no service bound or model loaded during this deployment |

The new command is `pythonw.exe -m yggdrasil --test-lab-only --data C:\Users\d1g1t\AppData\Local\YGGDRASIL\TestLabAPI4-60047ee\data\lab.sqlite3 --port 18865 --ollama-port 18866`, with the API 4 source directory as working directory. The service listens only on loopback. [The local selection file](</D:/YGGDRASIL/data/qualification/test-lab-api4-049/service-selection.json>) records this command, package identity and `auto_experiment=false`; [the launcher](</D:/YGGDRASIL/data/qualification/test-lab-api4-049/Launch-Test-Lab-API4.ps1>) verifies package, Python executable, and all packaged source file hashes before starting or reconnecting. Neither file changes the existing desktop shortcut or starts a worker. The new data root has a distinct 32-byte key and ACLs restricted to the owner, SYSTEM and Administrators. The old private key was not reused.

Before staging, an online SQLite backup captured the API 3 Lab database and its resource-governance database. Both backup integrity checks returned `ok`. The old key, logs, evidence folders, and desktop shortcut were separately copied into a private, owner-restricted directory. The private backup manifest SHA-256 is `70fce9a3cfa6d0c6cf27e465047a665a4d3ff90fe6515d08e31ce40a84bcf323`; its contents, including private key and file hashes, remain outside Git at `D:\YGGDRASIL\data\qualification\test-lab-api4-049\backup-api3-20261225-134634`. After deployment, the old key and shortcut still matched that manifest, the API 3 database reported zero configurations/runs/clearances and integrity `ok`, and all 209 files in its installed release manifest matched their hashes. API 3 still returned API version 3 on port 18765 with the same PID. The production runtime remained PID 11456 on port 8765 with the same command line and world path. All 212 packaged production source files matched its `fec833ce96c42e21c86095e04ac403b9222b5fc1` release manifest; no production or resident database was opened or modified by the new Test Lab.

## Package and configuration identity

| Artifact | SHA-256 |
| --- | --- |
| Exact API 4 release ZIP, 13,933,572 bytes | `ab91ffcead9e3d0b5883c47f0114e620cfe495d2f412e7eeb5f993b743002e5b` |
| API 4 `release.json` | `5898f55a517dee59c1c7b8833a6ab555238591ff865de347320dfe5adb79606c` |
| Served and packaged `web/test-lab-console.js` | `504e753a5744912e4b128f6c8470b4d243ab8a61a7694b92f15d1ba8c2a954fc` |
| Python 3.12 `pythonw.exe` | `d72294fb338bc2fc8896d25a7395a4db466425427e1559e77185d5135a830681` |
| Service selection JSON | `f827088b83c21b0ee26d1fe214dd997936dd3bac7e2ddf18861a9c7c827aace5` |
| Hash-checking PowerShell launcher | `2392ec0f1534d80ef3803308e91d29dc5073b5a73d32d5f58181728681044ef5` |

The release builder read the exact Git commit and produced a 219-entry package manifest; all 218 packaged source files were verified after extraction. The source worktree's report branch did not supply runtime bytes.

## Bundle, UI and safety checks

The new local Administrator UI imported `D:\YGGDRASIL\data\qualification\sable-neutral-offline-20261225-v4\public-summary.json` and `private-matched-requests.jsonl`. Their imported SHA-256 values were respectively `eb81fabbdf693263ed29246d21db2de4f6a3d33cc3166e045d2bb5440507f54d` and `f6a601771e452e2a20d95bb8f17d5e9c1893e689f49108548edf192b03cdfa09`; the pinned source snapshot hash was `bd119a71808db702d24f0355bb38597e10a151e64f93067e204d0c12b241f90c`. The reviewed validator accepted exactly 96 records: 48 existing-order and 48 neutral-order, eight matched pairs for each of six states. It validates request hashes, model/settings, legal action sets, observation order, decoder schema, and pair invariants. The UI confirmed 48 matched pairs across six states.

The saved configuration ID is `9a224f75821b4294aebc57321a87261b`; its sealed bundle ID is `7533616e0f44b575e70eb29d20873076ba9bf45958a27bd62df9890fd795c693`. The UI recovered it after page reload and the database recovered it after a graceful service stop and restart. It fixes Qwen `qwen3.8:27b`, two named conditions, 48 requests per condition, context 4096, output 640, temperature 0.65, and thinking off. The temporary 14:30 PST cutoff was saved solely to validate configuration; it is not a reservation or run authorization and must be replaced for a later approved run.

Read-only readiness reported READY for the sealed bundle, cutoff/margin, installed model tag, host memory, and free worker lease. It reported UNKNOWN for exact model digest until Start and BLOCKED for the fail-closed GPU baseline. No Start was attempted from the owner UI. A cookie-free `POST /api/test-lab/run/start` using the saved config was rejected with HTTP 403; run and clearance counts stayed zero. The reviewed API 4 source also requires local Administrator transport for GPU Start, signed single-use receipt verification, stable GPU baseline, worker/global GPU leases, and model residency checks in the worker (`yggdrasil/server.py`, `yggdrasil/test_lab.py`, `tools/test_lab_worker.py`). Fresh focused import/hash rejection tests passed 2/2. The source's previously published full CPU integration suite passed 405 tests with 8 skipped and no failures; this deployment did not repeat that broad suite.

There are **zero API 4 run rows, zero clearance rows, no worker process, no listener on 18866, and no resident model in `ollama ps`** at final verification. No API 4 inference or GPU reservation occurred. The new service is idle and independently accessible at `http://127.0.0.1:18865/`.

## Rollback rehearsal and remaining gates

The new API 4 backend was stopped gracefully from its own UI. Port 18865 closed while API 3 continued returning READY on 18765 and production remained on 8765. The verified launcher restarted only API 4; it returned API version 4 with new PID 59832, and the saved config and imported files remained intact. This demonstrates the immediate rollback: stop API 4 and use the unchanged API 3 service. The private backup is available if the old Lab files ever require an owner-approved restore; no restore was needed or performed. The original shortcut still points to API 3.

**Remaining gates for the separate experiment:** RIGR/owner authorization for a specific exclusive model-inference window, a fresh cutoff, a passing GPU baseline, Start-time model digest/residency checks, and the local Administrator Start path that creates and consumes the genuine single-use receipt. This deployment grants none of those. If readiness is BLOCKED, the experiment remains stopped.

## Reproduction

```powershell
Get-FileHash D:\YGGDRASIL\data\qualification\test-lab-api4-049\YGGDRASIL-049.test-lab-api4-60047ee.zip -Algorithm SHA256
Get-FileHash D:\YGGDRASIL\data\qualification\sable-neutral-offline-20261225-v4\public-summary.json,D:\YGGDRASIL\data\qualification\sable-neutral-offline-20261225-v4\private-matched-requests.jsonl -Algorithm SHA256
& D:\YGGDRASIL\data\qualification\test-lab-api4-049\Launch-Test-Lab-API4.ps1
Invoke-RestMethod http://127.0.0.1:18865/api/test-lab/ready
Invoke-RestMethod http://127.0.0.1:18765/api/test-lab/ready
Get-NetTCPConnection -State Listen -LocalPort 8765,18765,18865,18866 -ErrorAction SilentlyContinue | Select-Object LocalAddress,LocalPort,OwningProcess
python -m unittest tests.test_test_lab.TestLabTests.test_sealed_sable_import_is_hash_verified_and_profile_is_pinned tests.test_test_lab.TestLabTests.test_sealed_sable_import_rejects_unapproved_self_consistent_bundle -v
```

Run the final unittest command from the `60047ee` source worktree. The private backup manifest and service selection file retain exact paths and hashes needed for the local audit; neither contains a clearance receipt. The public report omits private key material and resident observations.
