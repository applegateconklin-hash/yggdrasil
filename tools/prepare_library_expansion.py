"""Validate acquired books and assemble the offline import bundle."""
import argparse
import csv
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from tools.acquire_library_expansion import SEEDS

SHELVES = (
    "Making and Crafts", "Art and Design", "Textiles and Everyday Skills", "Gardens and Plant Life",
    "Animals and Nature", "Earth, Weather and Space", "Mathematics and Science", "Engineering and Technology",
    "Music, Language and Literature", "Recreation, Culture and Exploration",
)
PD = "Public domain in the United States."
NOTE = ("Historical reading for study. Terminology and methods reflect the source period. "
        "Use current scientific, safety and animal-care guidance for practical decisions.")
GUTENBERG_MARKER = re.compile(
    r"(?im)^\*\*\*\s*(START|END) OF (?:THE|THIS) (?:PROJECT GUTENBERG )?EBOOK[^\n]*\*\*\*\s*$")
PUBLIC_FORMATS = {"Text", "EPUB", "DjVuTXT", "Text PDF"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def words(value):
    return " ".join(re.findall(r"\w+", value.casefold().replace("’", "")))


def matches(title, expected):
    left, right = words(title), words(expected)
    return bool(left and right and (left in right or right in left or SequenceMatcher(None, left, right).ratio() >= .64))


def listed_text(item):
    return [file for file in item.get("files", [])
            if file.get("format") in PUBLIC_FORMATS and file.get("private") not in ("true", "1", True)]


def original_archive(root, identifier, expected):
    item = json.loads((root / "archive-metadata" / f"{identifier}.json").read_text(encoding="utf8"))
    meta = item.get("metadata", {})
    if (meta.get("identifier") != identifier or meta.get("mediatype") != "texts"
            or not matches(str(meta.get("title", "")), expected)
            or meta.get("access-restricted-item") not in (None, False, "false", "0")
            or not listed_text(item)):
        raise ValueError(f"Original Archive record failed title or public-file verification for {identifier}.")
    return item, meta


def readable_text(raw, scanned=False):
    text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n\n")
    markers = list(GUTENBERG_MARKER.finditer(text))
    beginning = next((m.end() for m in markers if m.group(1).upper() == "START"), 0)
    end = next((m.start() for m in markers if m.group(1).upper() == "END" and m.start() > beginning), len(text))
    text = text[beginning:end].strip()
    if scanned:
        front = re.search(r"(?im)^\s*(PREFACE|INTRODUCTION)\s*$", text[:16000])
        if front and front.start() < len(text) // 6:
            text = text[front.start():]
    if ("\x00" in text or len(text) < 2800 or len(re.findall(r"\w+", text)) < 430
            or text.count("\ufffd") > len(text) / 1000):
        raise ValueError("The edition does not contain adequate readable text.")
    return text


def bounded_pages(text, width=1050):
    for paragraph in re.split(r"\n\s*\n", text):
        section = paragraph.strip()
        while len(section) > width:
            delimiter = section.rfind("\n", 500, width)
            if delimiter < 500:
                delimiter = section.rfind(" ", 500, width)
            delimiter = delimiter if delimiter >= 500 else width
            yield section[:delimiter].rstrip()
            section = section[delimiter:].lstrip("\n ")
        if section:
            yield section


def make_entry(root, destination, order, fields, substitutions, catalog, rights):
    subject, expected, original_id = fields
    source_item, source_meta = original_archive(root, original_id, expected)
    match = re.search(r"(\d+)gut$", original_id)
    key = f"pg-{int(match[1])}" if match else f"ia-{original_id}"
    replacement = substitutions.get(order)
    if replacement:
        key, reason = replacement
    else:
        reason = None
    path = root / "full-text" / f"{key}.txt"
    raw = path.read_bytes()
    url = path.with_suffix(".url").read_text().strip()
    parsed = urlsplit(url)
    native_archive_file = parsed.hostname == "archive.org"
    if parsed.scheme != "https" or (not native_archive_file and parsed.hostname != "www.gutenberg.org"):
        raise ValueError(f"Unverified text source for {order}.")
    if native_archive_file:
        prefix = f"/download/{original_id}/"
        filename = unquote(parsed.path.removeprefix(prefix))
        if not parsed.path.startswith(prefix) or not any(file["name"] == filename for file in listed_text(source_item)):
            raise ValueError(f"Unlisted Archive file for {order}.")
    if key.startswith("pg-"):
        ebook = key[3:]
        edition = catalog[ebook]
        title = edition["Title"]
        author = edition["Authors"]
        if (not (("en" in edition["Language"].split(";")) or
                 (subject == "Spanish" and "es" in edition["Language"].split(";"))) or rights[ebook]["rights"] != "Public domain in the USA."
                or not author or (not reason and not matches(title, expected))):
            raise ValueError(f"Official ebook identity, language or rights did not verify for {order}.")
        if not native_archive_file and parsed.path != f"/cache/epub/{ebook}/pg{ebook}.txt":
            raise ValueError(f"Unexpected official edition download URL for {order}.")
        edition_id = f"Gutenberg ebook {ebook}, digital release {edition['Issued']}"
        stable_url = f"https://www.gutenberg.org/ebooks/{ebook}"
        stable_rights = f"https://www.gutenberg.org/cache/epub/{ebook}/pg{ebook}.rdf"
        related = edition["Subjects"].split("; ")[:3]
    else:
        year = str(source_meta.get("date", ""))
        title, author = source_meta["title"], source_meta.get("creator")
        if not native_archive_file or not re.fullmatch(r"\d{4}", year) or not 1700 < int(year) < 1923 or not author:
            raise ValueError(f"Digitized original edition and U.S. public-domain date did not verify for {order}.")
        if not isinstance(author, str):
            author = "; ".join(author)
        edition_id = f"Digitized print edition, {year}"
        stable_url = f"https://archive.org/details/{original_id}"
        stable_rights = f"https://archive.org/metadata/{original_id}"
        topics = source_meta.get("subject", [])
        related = [topics] if isinstance(topics, str) else topics[:3]
    full_text = readable_text(raw, scanned=key.startswith("ia-"))
    shelf = SHELVES[(order - 1) // 10]
    description = f"An introductory shelf selection on {subject.lower()} by {author}."
    cover = f"{title}\n{author}\n{shelf} · {subject} · Introductory\n{edition_id}\n{description}\n{NOTE}"
    body = ("\n\n".join([cover, *bounded_pages(full_text)]) + "\n").encode("utf-8")
    resource = f"library-001-{key}"
    (destination / "texts" / f"{resource}.txt").write_bytes(body)
    pdf_source = native_archive_file and parsed.path.endswith(".pdf")
    canonical = root / "source-pdf" / Path(parsed.path).name if pdf_source else path
    canonical_bytes = canonical.read_bytes()
    return {
        "number": order, "id": resource, "title": " ".join(title.split()), "author": author,
        "shelf": shelf, "subject": subject, "difficulty": "Introductory", "description": description,
        "related_subjects": [value for value in related if value],
        "original_archive_identifier": original_id, "original_archive_title": source_meta["title"],
        "archive_metadata": f"https://archive.org/metadata/{original_id}",
        "source_url": url, "edition_url": stable_url, "rights_record": stable_rights, "edition": edition_id,
        "license": PD, "historical_note": NOTE, "substitution_reason": reason,
        "source_format": "PDF with extracted layout text" if pdf_source else "UTF-8 text",
        "source_bytes": len(canonical_bytes), "source_sha256": digest(canonical_bytes),
        "text_content_sha256": digest(full_text.encode("utf8")),
        "installed_bytes": len(body), "installed_sha256": digest(body),
    }


def prepare(root, destination):
    rights = json.loads((root / "official-gutenberg-rights.json").read_text(encoding="utf8"))
    with (root / "pg_catalog.csv").open(encoding="utf-8-sig", newline="") as source:
        catalog = {row["Text#"]: row for row in csv.DictReader(source)}
    substitutions = {}
    for line in (SEEDS / "substitutions.psv").read_text(encoding="utf8").splitlines():
        ordinal, key, reason = line.split("|", 2)
        substitutions[int(ordinal)] = key, reason
    records = [line.split("|", 2) for line in (SEEDS / "candidates.psv").read_text(encoding="utf8").splitlines()]
    if len(records) != 100 or len({row[2] for row in records}) != 100:
        raise ValueError("The acquisition list must contain one hundred distinct Archive identifiers.")
    (destination / "texts").mkdir(parents=True, exist_ok=False)
    entries = []
    failures = []
    for order, fields in enumerate(records, 1):
        try:
            entries.append(make_entry(root, destination, order, fields, substitutions, catalog, rights))
        except (OSError, ValueError, KeyError, StopIteration) as error:
            failures.append({"number": order, "problem": str(error)})
    if failures:
        (destination / "rejected.json").write_text(json.dumps(failures, indent=2), encoding="utf8")
        raise ValueError(f"{len(failures)} entries require substitutions or manual review.")
    for field in ("id", "title", "text_content_sha256"):
        if len({words(entry[field]) for entry in entries}) != 100:
            raise ValueError(f"Duplicate {field} in the import bundle.")
    manifest = {"release": "vesper-library-expansion-001", "distinct_books": 100,
                "installed_payload_bytes": sum(entry["installed_bytes"] for entry in entries), "books": entries}
    (destination / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                               encoding="utf8", newline="\n")
    print(f"Prepared {len(entries)} verified books ({manifest['installed_payload_bytes']:,} bytes of reading text).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    prepare(args.sources.resolve(), args.bundle.resolve())


if __name__ == "__main__":
    main()
