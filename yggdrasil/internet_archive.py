"""Anonymous Internet Archive HTTPS access with typed requests and bounded retrieval."""

from contextlib import closing
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
import hashlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
import textwrap
import threading
import time
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit


ORIGIN = "https://archive.org"
ITEM = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", re.ASCII)
DOWNLOAD_HOST = re.compile(r"(?:ia[0-9]{3,9}|dn[0-9]{3,9})\.(?:us|eu|ca)\.archive\.org", re.ASCII)
FILENAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._(),'-]{0,174}\.txt", re.ASCII | re.IGNORECASE)
PUBLIC_TERM = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,'-]{0,79}", re.ASCII)
MODEL_HEADER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,180}", re.ASCII)
TEXT_FORMATS = {"text", "djvutxt", "utf-8 text", "plain text"}
SEARCH_FIELDS = {"subject": "subject", "title": "title", "author": "creator"}
SECTION_CHARS = 1200
MAX_METADATA = 320_000
MAX_SEARCH = 160_000
MAX_DOWNLOAD = 1_500_000
DEFAULT_DAILY = 8 * 1024 * 1024
DEFAULT_CACHE = 16 * 1024 * 1024
SEARCH_ROWS = 12
RIGHTS_PATHS = {"/publicdomain/mark/1.0", "/publicdomain/zero/1.0",
                "/licenses/by/3.0", "/licenses/by/4.0", "/licenses/by-sa/3.0", "/licenses/by-sa/4.0"}
RESTRICTION_FIELDS = ("access-restricted-item", "access-restricted", "isrestricted", "private",
                      "nodownload", "no-download", "lending", "drm", "is_dark", "is-dark")
RESTRICTED_COLLECTIONS = {"inlibrary", "printdisabled", "browserlending", "lendinglibrary", "loggedin"}
RESTRICTED_RIGHTS = ("all rights reserved", "permission required", "no redistribution", "no reproduction",
                     "borrowing only", "lending only", "may not be reproduced", "access restricted")

PUBLIC_SEARCHES = {
    "astronomy": ("subject", "astronomy"), "botany": ("subject", "botany"),
    "gardening": ("subject", "gardening"), "geology": ("subject", "geology"),
    "rivers": ("subject", "rivers"), "birds": ("subject", "birds"),
    "mathematics": ("subject", "mathematics"), "engineering": ("subject", "engineering"),
    "woodworking": ("subject", "woodworking"), "architecture": ("subject", "architecture"),
    "music": ("subject", "music"), "drawing": ("subject", "drawing"),
    "history": ("subject", "history"), "poetry": ("subject", "poetry"),
    "travel": ("subject", "travel"), "folklore": ("subject", "folklore"),
    "philosophy": ("subject", "philosophy"), "language": ("subject", "language"),
    "somerville": ("author", "Mary Somerville"), "austen": ("author", "Jane Austen"),
    "faraday": ("author", "Michael Faraday"), "babbage": ("author", "Charles Babbage"),
    "woolf": ("author", "Virginia Woolf"), "thoreau": ("author", "Henry David Thoreau"),
    "pride-prejudice": ("title", "Pride and Prejudice"),
    "story-heavens": ("title", "The Story of the Heavens"),
    "nature-study": ("title", "Handbook of Nature Study"),
}


class ArchiveError(ValueError):
    def __init__(self, message, *, retry=None, temporary=False):
        super().__init__(message)
        self.retry = retry
        self.temporary = temporary


def identifier(value):
    if not isinstance(value, str) or not ITEM.fullmatch(value) or ".." in value:
        raise ArchiveError("Invalid Internet Archive item identifier.")
    return value


def filename(value):
    if (not isinstance(value, str) or not FILENAME.fullmatch(value) or ".." in value
            or value != value.strip() or value.startswith(".")):
        raise ArchiveError("Invalid Internet Archive text filename.")
    return value


def short(value, limit):
    if isinstance(value, list):
        value = ", ".join(item for item in value[:8] if isinstance(item, str))
    if not isinstance(value, str):
        return ""
    return " ".join("".join(char if char.isprintable() else " " for char in value[:limit * 3]).split())[:limit]


def public_rights(record):
    value = record.get("licenseurl")
    if isinstance(value, list) and len(value) == 1:
        value = value[0]
    if isinstance(value, str) and len(value) < 150:
        try:
            link = urlsplit(value)
            path = link.path.rstrip("/")
            if (link.scheme in {"http", "https"} and link.netloc in {"creativecommons.org", "www.creativecommons.org"}
                    and not link.query and not link.fragment and path in RIGHTS_PATHS):
                return "https://creativecommons.org" + path + "/"
        except ValueError:
            pass
    declared = short(record.get("rights"), 160).strip(".").casefold()
    if declared in {"public domain", "public domain in the usa", "public domain in the united states"}:
        return short(record.get("rights"), 160)
    # A GPL for a surrounding tool, a file being downloadable, and date alone
    # are not affirmative rights signals for this document.
    return None


def restricted(record):
    for key in RESTRICTION_FIELDS:
        if key in record:
            values = record[key] if isinstance(record[key], list) else [record[key]]
            if any(value not in (None, False, 0, "", "0", "false", "False", "no", "No") for value in values):
                return True
    collection = record.get("collection", [])
    if isinstance(collection, str):
        collection = [collection]
    if not isinstance(collection, list) or any(type(name) is not str for name in collection):
        return True
    rights = short(record.get("rights"), 900).casefold()
    return bool(RESTRICTED_COLLECTIONS.intersection(name.lower() for name in collection)
                or any(phrase in rights for phrase in RESTRICTED_RIGHTS))


def record_summary(record):
    item = identifier(record.get("identifier"))
    rights = public_rights(record)
    if restricted(record) or not rights:
        raise ArchiveError("This item lacks sufficiently clear public reading rights or is restricted.")
    title = short(record.get("title"), 150)
    if not title:
        raise ArchiveError("The item is missing its title.")
    return {"id": item, "title": title, "author": short(record.get("creator"), 100),
            "subject": short(record.get("subject"), 155), "published": short(record.get("date"), 30),
            "publisher": short(record.get("publisher"), 90), "description": short(record.get("description"), 550),
            "rights": rights, "url": f"{ORIGIN}/details/{quote(item)}", "provenance": "Internet Archive item metadata"}


def eligible_file(payload, requested, maximum):
    if not isinstance(payload, dict) or not isinstance(payload.get("metadata"), dict):
        raise ArchiveError("The item did not provide readable metadata.")
    metadata = payload["metadata"]
    if metadata.get("identifier") != requested or metadata.get("mediatype") != "texts" or restricted(payload) or restricted(metadata):
        raise ArchiveError("This item is unavailable to anonymous public-text reading.")
    summary = record_summary(metadata)
    files = payload.get("files")
    if not isinstance(files, list):
        raise ArchiveError("The source did not provide a file manifest.")
    choices = []
    for item in files[:500]:
        if not isinstance(item, dict) or restricted(item):
            continue
        try:
            name = filename(item.get("name"))
            size = item.get("size", "")
            if type(size) not in (int, str) or not str(size).isascii() or not re.fullmatch(r"[0-9]{1,12}", str(size)):
                continue
            size = int(size)
        except ArchiveError:
            continue
        fmt = item.get("format")
        if not isinstance(fmt, str) or fmt.strip().lower() not in TEXT_FORMATS or not 1 <= size <= maximum:
            continue
        if any(key in item for key in ("encryption", "password", "external-identifier")):
            continue
        checksum = item.get("sha1")
        if checksum is not None and (not isinstance(checksum, str) or not re.fullmatch(r"[a-f0-9]{40}", checksum)):
            continue
        choices.append((0 if fmt.strip().lower() in {"text", "utf-8 text", "plain text"} else 1, size, name, checksum))
    if not choices:
        raise ArchiveError("The item has no eligible plain-text file within the size limit.")
    _, size, name, checksum = min(choices, key=lambda item: item[:3])
    return summary, name, size, checksum


def retry_time(value, now):
    if not value or len(value) > 180:
        return None
    if re.fullmatch(r"[0-9]{1,12}", value.strip()):
        return now + int(value)
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo:
            return max(now, parsed.timestamp())
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def target(url, *, download=None, same_api=None):
    if not isinstance(url, str) or len(url) > 2500 or any(not ch.isprintable() or ch == "\\" for ch in url):
        raise ArchiveError("Invalid Archive destination.")
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
    except ValueError as exc:
        raise ArchiveError("Invalid Archive destination.") from exc
    if (parsed.scheme != "https" or not host or parsed.fragment or parsed.netloc != host
            or (host != "archive.org" and not DOWNLOAD_HOST.fullmatch(host))):
        raise ArchiveError("Only approved Internet Archive HTTPS endpoints are permitted.")
    try:
        path = unquote(parsed.path, encoding="utf-8", errors="strict")
    except UnicodeError as exc:
        raise ArchiveError("Invalid Archive path encoding.") from exc
    if download:
        item, name = download
        canonical = f"/download/{item}/{name}"
        file_node = re.fullmatch(r"/[0-9]{1,5}/items/([^/]+)/([^/]+)", path)
        on_node = file_node and tuple(file_node.groups()) == download and DOWNLOAD_HOST.fullmatch(host)
        if parsed.query or not (on_node or (host == "archive.org" and path == canonical)):
            raise ArchiveError("The download redirect did not match the verified Archive file.")
    elif host != "archive.org" or (path, parsed.query) != same_api:
        raise ArchiveError("The redirect did not match the selected Archive API request.")
    return parsed


def public_addresses(host, resolver=socket.getaddrinfo):
    addresses = resolver(host, 443, type=socket.SOCK_STREAM)
    if not addresses:
        raise ArchiveError("The Archive host did not resolve.", temporary=True)
    for family, _, _, _, sockaddr in addresses:
        address = ipaddress.ip_address(sockaddr[0])
        if (family not in (socket.AF_INET, socket.AF_INET6) or not address.is_global or address.is_multicast
                or address.is_loopback or (isinstance(address, ipaddress.IPv6Address) and (
                    address.ipv4_mapped or address.sixtofour or address.teredo or address.scope_id))):
            raise ArchiveError("The Archive host resolved to an unapproved network address.")
    return addresses


class PinnedConnection(http.client.HTTPSConnection):
    def connect(self):
        addresses = public_addresses(self.host)
        end = time.monotonic() + self.timeout
        last = None
        for family, kind, proto, _, sockaddr in addresses:
            remaining = end - time.monotonic()
            if remaining <= 0:
                break
            raw = socket.socket(family, kind, proto)
            try:
                raw.settimeout(min(remaining, 3))
                raw.connect(sockaddr)
                raw.settimeout(max(.1, end - time.monotonic()))
                self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
                return
            except ssl.SSLError:
                raw.close()
                raise
            except OSError as exc:
                raw.close()
                last = exc
        raise TimeoutError("Archive connection could not be established.") from last


def split_sections(content):
    if len(content) < 80 or "\x00" in content or re.match(r"\s*<(?:!doctype|html|head|body|script)\b", content[:400], re.I):
        raise ArchiveError("The Archive file was not readable plain text.")
    original = "".join(ch if ch.isprintable() or ch in "\n\r\t" else " " for ch in content)
    sections = textwrap.wrap(original, width=SECTION_CHARS, break_long_words=True, break_on_hyphens=False,
                             replace_whitespace=True, drop_whitespace=True)
    if not sections or not any(ch.isalpha() for ch in original[:700]):
        raise ArchiveError("The Archive file did not contain readable text.")
    return sections


@dataclass(frozen=True)
class Settings:
    cache_bytes: int = DEFAULT_CACHE
    daily_bytes: int = DEFAULT_DAILY
    extra: tuple = ()

    @classmethod
    def from_file(cls, path):
        try:
            values = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ArchiveError("Cannot read the private Archive settings.") from exc
        if not isinstance(values, dict) or values.keys() - {"cache_mib", "daily_mib", "public_searches"}:
            raise ArchiveError("The Archive configuration includes an unsupported setting.")
        cache, daily = values.get("cache_mib", 16), values.get("daily_mib", 8)
        if type(cache) is not int or not 2 <= cache <= 64 or type(daily) is not int or not 1 <= daily <= 32:
            raise ArchiveError("Use 2–64 MiB of storage and 1–32 MiB of daily bandwidth.")
        extra = values.get("public_searches", [])
        if not isinstance(extra, list) or len(extra) > 20:
            raise ArchiveError("Use a list of up to twenty additional public bibliographic searches.")
        entries = []
        for item in extra:
            if (not isinstance(item, dict) or item.keys() != {"field", "term"} or
                    not isinstance(item["field"], str) or item["field"] not in SEARCH_FIELDS or
                    not isinstance(item["term"], str) or not PUBLIC_TERM.fullmatch(item["term"])):
                raise ArchiveError("Public searches accept a short title, subject or author.")
            entries.append((item["field"], item["term"]))
        return cls(cache * 1024 * 1024, daily * 1024 * 1024, tuple(entries))

    def searches(self):
        extra = {"owner-" + hashlib.sha256((field + ":" + term).encode()).hexdigest()[:12]: (field, term)
                 for field, term in self.extra}
        return PUBLIC_SEARCHES | extra


class Client:
    def __init__(self, reserve, available, *, connector=PinnedConnection, minimum_interval=1.5,
                 clock=time.time, stop=None):
        self.reserve = reserve
        self.available = available
        self.connector = connector
        self.minimum_interval = minimum_interval
        self.clock = clock
        self.stop = stop or threading.Event()
        self.next_request = 0.0
        self.tls = ssl.create_default_context()

    def request(self, path, query, model, *, expected, maximum, download=None):
        if not isinstance(model, str) or not MODEL_HEADER.fullmatch(model):
            raise ArchiveError("The configured model tag cannot be sent in the Archive agent header.")
        url = ORIGIN + path + ("?" + query if query else "")
        for hop in range(3):
            fields = target(url, download=download, same_api=(path, query))
            remaining = self.next_request - time.monotonic()
            if remaining > 0 and self.stop.wait(remaining):
                raise ArchiveError("Internet Archive access is disabled.")
            if self.stop.is_set() or not self.available():
                raise ArchiveError("Internet Archive access is disabled.")
            byte_limit = min(maximum, self.reserve(None))
            if byte_limit < 1:
                raise ArchiveError("The daily Internet Archive bandwidth budget is exhausted.")
            self.next_request = time.monotonic() + self.minimum_interval
            resource = fields.path + ("?" + fields.query if fields.query else "")
            try:
                connector = self.connector(fields.hostname, timeout=8, context=self.tls)
                with closing(connector) as connection:
                    connection.request("GET", resource, headers={
                        "User-Agent": f"YGGDRASIL/1.0 (Internet Archive reader; model: {model})",
                        "Accept": expected, "Accept-Encoding": "identity",
                    })
                    with connection.getresponse() as response:
                        if response.status in (301, 302, 303, 307, 308):
                            if hop == 2 or not download:
                                raise ArchiveError("Unexpected Archive redirect.")
                            location = response.getheader("Location")
                            if not location:
                                raise ArchiveError("The download redirect was missing a destination.")
                            url = urljoin(url, location)
                            continue
                        if response.status in (429, 503):
                            raise ArchiveError("The Archive asked this reader to slow down.",
                                               retry=retry_time(response.getheader("Retry-After"), self.clock()),
                                               temporary=True)
                        if response.status != 200:
                            raise ArchiveError(f"The Archive returned HTTP {response.status}.",
                                               temporary=response.status >= 500)
                        content_type = response.getheader("Content-Type", "").lower().partition(";")[0].strip()
                        allowed_types = ({"text/plain", "application/octet-stream"} if download else {"application/json"})
                        if content_type not in allowed_types or response.getheader("Content-Encoding", "identity") != "identity":
                            raise ArchiveError("The Archive response did not use the expected readable format.")
                        length = response.getheader("Content-Length")
                        if length and (not length.isascii() or not length.isdigit() or len(length) > 12
                                       or int(length) > byte_limit):
                            raise ArchiveError("The Archive response exceeded the remaining storage or bandwidth budget.")
                        return self.read_body(response, byte_limit)
            except ArchiveError:
                raise
            except (OSError, http.client.HTTPException, ValueError) as exc:
                raise ArchiveError("The Archive network request failed.", temporary=True) from exc
        raise ArchiveError("Too many Archive file redirects.")

    def read_body(self, response, byte_limit):
        end = time.monotonic() + 20
        data = bytearray()
        while True:
            if self.stop.is_set() or not self.available():
                raise ArchiveError("Internet Archive access is disabled.")
            if time.monotonic() >= end:
                raise ArchiveError("The Archive response did not finish in time.", temporary=True)
            piece = response.read1(min(32_768, byte_limit - len(data) + 1))
            if not piece:
                return bytes(data)
            self.reserve(len(piece))
            data.extend(piece)
            if len(data) > byte_limit:
                raise ArchiveError("The Archive response exceeded the byte limit.")

    def json_response(self, path, query, model, maximum):
        data = self.request(path, query, model, expected="application/json", maximum=maximum)
        try:
            result = json.loads(data)
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise ArchiveError("The Archive supplied malformed JSON.", temporary=True) from exc
        if not isinstance(result, dict):
            raise ArchiveError("The Archive result could not be read.")
        return result

    def search(self, field, term, page, model):
        if not isinstance(field, str) or field not in SEARCH_FIELDS or not isinstance(term, str) or not PUBLIC_TERM.fullmatch(term):
            raise ArchiveError("Choose a public bibliographic search key.")
        if type(page) is not int or not 1 <= page <= 4:
            raise ArchiveError("Choose one of the first four pages.")
        query = f'mediatype:texts AND NOT access-restricted-item:true AND (licenseurl:* OR collection:gutenberg) AND {SEARCH_FIELDS[field]}:"{term}"'
        fields = ("identifier", "title", "creator", "subject", "date", "publisher", "description", "rights",
                  "licenseurl", "access-restricted-item", "collection")
        parameters = [("q", query), ("rows", SEARCH_ROWS), ("page", page), ("output", "json")]
        parameters.extend(("fl[]", name) for name in fields)
        body = self.json_response("/advancedsearch.php", urlencode(parameters), model, MAX_SEARCH)
        response = body.get("response", {})
        if not isinstance(response, dict) or not isinstance(response.get("docs"), list):
            raise ArchiveError("The Archive omitted valid search results.", temporary=True)
        books = []
        for record in response["docs"][:SEARCH_ROWS]:
            if isinstance(record, dict):
                try:
                    books.append(record_summary(record))
                except ArchiveError:
                    continue
        count = response.get("numFound")
        return {"books": books, "more": type(count) is int and count > SEARCH_ROWS * page and page < 4}

    def book(self, item, model):
        key = identifier(item)
        metadata = self.json_response(f"/metadata/{quote(key)}", "", model, MAX_METADATA)
        info, name, size, checksum = eligible_file(metadata, key, MAX_DOWNLOAD)
        data = self.request(f"/download/{quote(key)}/{quote(name)}", "", model,
                            expected="text/plain, application/octet-stream", maximum=size, download=(key, name))
        if len(data) != size or (checksum and hashlib.sha1(data).hexdigest() != checksum):
            raise ArchiveError("The text did not match its verified Archive file manifest.")
        try:
            sections = split_sections(data.decode("utf-8-sig"))
        except UnicodeError as exc:
            raise ArchiveError("The selected file was not readable UTF-8 text.") from exc
        return {"info": info | {"file": name, "downloaded_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()},
                "sections": sections}
