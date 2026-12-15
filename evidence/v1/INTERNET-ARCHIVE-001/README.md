# Internet Archive qualification

| Runtime | Tested source | Automated tests | Live Archive and Windows Chrome |
| --- | --- | ---: | --- |
| V1 Foundations | `bcaea62de1105afebf9f694ce86e89492e0ecd1c` | 67 passed | [Report](v1-live-http.json), [Observer screenshot](v1-observer.png) |
| Genesis compatibility | `29c6637b77a37da072bc3f57b9ffc6e245accc0f` | 31 passed | [Report](genesis-live-http.json), [Observer screenshot](genesis-observer.png) |

Both clean runtime checkouts retrieved seven records for a public title search. Both anonymously verified the source metadata and Gutenberg plain-text file and retrieved the same 187,660-byte object, then read, bookmarked and noted the real second passage. The file manifest and the retrieved object's SHA-256 are recorded in the reports. Verified continued reading after disabling public access and shutting down and reopening on the same disposable database. The local API took at most 16 ms over 45 samples on V1 and 31 ms over 46 samples on Genesis during live requests. The fixture chose actions deterministically. Windows Chrome was installed and ran headlessly.

Automated coverage exercised malformed responses, oversized input, retry scheduling, restricted and unknown rights, rejected arbitrary URLs and private/alternate IP destinations, hostile source text, disabled network, misplaced actions and persistent authored notes. In the compatibility rehearsal, a paused copy of the sealed owner baseline retained its identity, existing historical records and eight offline books. Schema 1 passed integrity checks. A separate disposable Genesis database with the live reading was migrated to V1 schema 10 with all eight reader tables preserved byte-for-byte at the row level. Installed code, shortcut and owner database were left alone.

Independent real Ollama selection remains unverified. At the qualification checkpoint the installed world was running with the existing local Ollama endpoint. No competing generation workload was sent. Production rollout requires a separately authorized maintenance window after qualification. The compatibility release and controlled procedure are on [compat/genesis-internet-archive](https://github.com/applegateconklin-hash/yggdrasil/tree/compat/genesis-internet-archive).
