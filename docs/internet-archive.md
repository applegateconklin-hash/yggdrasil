# Internet Archive reading

The home computer and library offer anonymous, read-only Internet Archive discovery. Offline books remain available at both. The inhabitant independently chooses whether to search, inspect, read, take notes, bookmark, shelve or recommend an item. Observer → Internet Archive shows the current passage, source attribution, reading progress, discovered books and notes.

In a running build that includes the reader, open Administrator → Controls and select **Enable online discovery**. This is a per-world setting and starts disabled in a fresh world. Disable online discovery in the same place to cancel queued access and prevent further requests. Previously cached passages, notes and the offline shelf remain available. **Use Internet Archive only while online** hides the local catalog from inhabitant choices. Switching online discovery off brings the local catalog back automatically. Visitors can still inspect the offline books.

## Which requests leave the computer

The model chooses a short key from public subject, author and title searches. Only the key's canonical public bibliography leaves the app. Journals, messages, search history from other providers and free-form model input never become Archive queries. To add a public search, use a private `data/internet-archive.json` settings file and restart the backend during an authorized window.

```json
{
  "cache_mib": 16,
  "daily_mib": 8,
  "public_searches": [
    {"field": "title", "term": "The Life of the Fields"}
  ]
}
```

Up to 20 added public searches are supported. Storage for passage text can be set from 2–64 MiB and downloaded response bytes from 1–32 MiB per UTC day. Discovery browsing has a four-page limit per query, a six-hour search cache, a global one-job queue, request spacing and bounded backoff. The daily transfer budget covers response bodies. The reader supports manifest-verified UTF-8 text and OCR derivatives up to 1.5 MB, split into passages of at most 1,200 characters. Scans, formats requiring rendering, unclear or conflicting rights, DRM, lending and login are excluded. Cache limits can leave additional discoveries available as bibliographic records after the text cache fills.

The provider uses the Internet Archive Advanced Search and item Metadata APIs. It validates affirmative rights metadata, the selected file and official HTTPS redirects, then pins each connection to a vetted public address. Rights are recorded as declared by the source. The application does not grant new rights. Metadata, quoted passages and notes stay distinct. The public reader has no tools for credentials, uploads, arbitrary URLs, filesystem access or privileged actions. [Internet Archive API portal](https://archive.org/developers/) · [Automated-access guidance](https://archive.org/developers/bots.html) · [Item Metadata API](https://archive.org/developers/md-read.html)

Books, passage progress, notes, provenance, bookmarks and completed reading history are part of the world database. Backups include them. A restart reopens the selected work at its last position. The reader tables are introduced in schema 10 and remain part of subsequent V1 schemas. Upgrade an earlier database on a staged copy using `tools.preserve`.

## Qualification

`python -m tools.archive_qualify evidence/runs/private/archive-check --browser` uses a new disposable database, live Archive HTTPS and installed headless Chrome. It uses deterministic cognition and does not use Ollama. Omit `--browser` to exercise the network and persistence without Playwright. For independent real-model qualification, use `python -m tools.smoke --internet-archive --seconds 1800 --output evidence/runs/private/archive-autonomy` only when the local inference endpoint is available for this isolated world. The inhabitant may choose other activities. The run records the choices observed.
