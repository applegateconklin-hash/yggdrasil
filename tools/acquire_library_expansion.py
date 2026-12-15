"""Retrieve full texts from verified item identifiers for the local library."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import threading
import time
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

LIMIT = 5 * 1024 * 1024
HOSTS = {"www.gutenberg.org", "gutenberg.org", "archive.org"}
GATE = threading.Lock()
NEXT_REQUEST = {}
SEEDS = Path(__file__).resolve().parents[1] / "content/library-expansion-001"


def public_download(url):
    destination = urlsplit(url)
    return (destination.scheme == "https"
            and (destination.hostname in HOSTS or (destination.hostname or "").endswith(".archive.org"))
            and not destination.username and not destination.password and destination.port in (None, 443))


class PublicRedirects(HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, new_url):
        if not public_download(new_url):
            raise ValueError("Unexpected download destination.")
        return super().redirect_request(req, fp, code, msg, headers, new_url)


def get(url, *, limit=LIMIT, minimum=2000):
    host = urlsplit(url).hostname
    if not public_download(url):
        raise ValueError("Unsupported source.")
    with GATE:
        now = time.monotonic()
        start = max(now, NEXT_REQUEST.get(host, now))
        NEXT_REQUEST[host] = start + 0.8
    time.sleep(max(0, start - time.monotonic()))
    req = Request(url, headers={"User-Agent": "YGGDRASIL personal offline library/1.0"})
    with build_opener(PublicRedirects()).open(req, timeout=14) as response:
        body = response.read(limit + 1)
    if not minimum <= len(body) <= limit:
        raise ValueError("Download exceeds the size bounds or is incomplete.")
    return body


def collect_metadata(identifier, destination):
    if not re.fullmatch(r"[A-Za-z0-9_-]{4,80}", identifier):
        raise ValueError("Invalid Archive identifier.")
    path = destination / f"{identifier}.json"
    if path.is_file():
        return
    url = f"https://archive.org/metadata/{identifier}"
    for attempt in range(2):
        try:
            document = json.loads(get(url, limit=6_000_000, minimum=1))
            if document.get("metadata", {}).get("identifier") != identifier:
                raise ValueError(f"No matching Archive metadata for {identifier}.")
            path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf8")
            return
        except (OSError, ValueError):
            if attempt == 1:
                raise
            time.sleep(1)


def scan(root, identifier):
    item = json.loads((root / "archive-metadata" / (identifier + ".json")).read_text(encoding="utf8"))
    if item.get("metadata", {}).get("access-restricted-item") in (True, "true", "1"):
        raise ValueError("Restricted collection.")
    for file in item.get("files", []):
        if file.get("format") == "DjVuTXT" and not file.get("private"):
            name = file["name"]
            return f"https://archive.org/download/{identifier}/{quote(name, safe='')}"
    raise ValueError("No public text file in the Archive metadata.")


def collect(record, root):
    key, identifier = record
    destination = root / "full-text" / (key + ".txt")
    if destination.is_file():
        return key, True
    url = ""
    for attempt in range(2):
        try:
            url = (f"https://www.gutenberg.org/cache/epub/{key[3:]}/pg{key[3:]}.txt"
                   if key.startswith("pg-") else scan(root, identifier))
            content = get(url)
            text = content.decode("utf-8-sig", errors="strict")
            if "\x00" in text or "<html" in text[:500].lower():
                raise ValueError("The download is not a UTF-8 book.")
            destination.write_bytes(content)
            destination.with_suffix(".url").write_text(url, encoding="utf8")
            return key, True
        except (OSError, ValueError) as error:
            if attempt == 1:
                destination.with_suffix(".error").write_text(f"{type(error).__name__}: {error}", encoding="utf8")
            else:
                time.sleep(1)
    return key, False


def records():
    candidates = [row.split("|") for row in (SEEDS / "candidates.psv").read_text(encoding="utf8").splitlines()]
    for fields in candidates:
        identifier = fields[2]
        match = re.search(r"(\d+)gut$", identifier)
        if match:
            yield f"pg-{int(match[1])}", identifier
        else:
            yield f"ia-{identifier}", identifier
    revisions = SEEDS / "substitutions.psv"
    if revisions.is_file():
        for line in revisions.read_text(encoding="utf8").splitlines():
            if line.strip():
                _, replacement, _ = line.split("|", 2)
                if not re.fullmatch(r"pg-[1-9][0-9]*", replacement):
                    raise ValueError("Substitutions require a verified Gutenberg ebook id.")
                yield replacement, ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--metadata", action="store_true", help="Fetch and cache Archive item records only.")
    args = parser.parse_args()
    root = args.output.resolve()
    if args.metadata:
        destination = root / "archive-metadata"
        destination.mkdir(parents=True, exist_ok=True)
        identifiers = [identifier for _, identifier in records() if identifier]
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda identifier: collect_metadata(identifier, destination), identifiers))
        print(f"Archive metadata available for {len(identifiers)} candidates.")
        return
    (root / "full-text").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda item: collect(item, root), dict.fromkeys(records())))
    for key, success in results:
        if not success:
            print(f"{key}: unavailable")
    print(f"Verified UTF-8 downloads: {sum(value for _, value in results)}/{len(results)}")


if __name__ == "__main__":
    main()
