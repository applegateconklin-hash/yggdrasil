"""Reconstruct the text-only editions of the four PDF-source math titles."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
from urllib.parse import quote

import pymupdf

from tools.acquire_library_expansion import get, records

MATH_EDITIONS = {"pg-13309", "pg-31246", "pg-32973", "pg-33063"}
PDF_LIMIT = 24 * 1024 * 1024


def verified_pdf(root, number, identifier):
    metadata = json.loads((root / "archive-metadata" / f"{identifier}.json").read_text(encoding="utf8"))
    name = f"{number}-pdf.pdf"
    entry = next(file for file in metadata["files"]
                 if file["name"] == name and file["format"] == "Text PDF" and not file.get("private"))
    size = int(entry["size"])
    if not 0 < size <= PDF_LIMIT:
        raise ValueError(f"The PDF for {identifier} is outside the size limit.")
    pdf = root / "source-pdf" / name
    if pdf.is_file():
        content = pdf.read_bytes()
    else:
        for host in (metadata["d1"], metadata["d2"]):
            path = quote(f"{metadata['dir']}/{name}", safe="/")
            try:
                content = get(f"https://{host}{path}", limit=size, minimum=size)
                break
            except (OSError, ValueError):
                if host == metadata["d2"]:
                    raise
    if len(content) != size or hashlib.sha1(content).hexdigest() != entry["sha1"]:
        raise ValueError(f"The PDF for {identifier} disagrees with its Archive checksum.")
    if not pdf.is_file():
        pdf.write_bytes(content)
    return pdf


def convert(root, edition):
    key, identifier = edition
    pdf = verified_pdf(root, key.removeprefix("pg-"), identifier)
    with pymupdf.open(pdf) as document:
        if document.needs_pass or len(document) < 20:
            raise ValueError("Book PDF is encrypted or incomplete.")
        paragraphs = []
        for page in document:
            paragraphs.extend(block[4].strip() for block in page.get_text("blocks", sort=True)
                              if block[6] == 0 and block[4].strip())
        text = "\n\n".join(paragraphs).replace("\x00", "")
        if len(text) < 15000 or text.count("\ufffd") > len(text) / 1000:
            raise ValueError("The source math PDF did not yield a readable text.")
        out = root / "full-text" / f"{key}.txt"
        out.write_text(text, encoding="utf8", newline="\n")
        out.with_suffix(".url").write_text(f"https://archive.org/download/{identifier}/{pdf.name}", encoding="utf8")
        return key, len(document), len(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    root = parser.parse_args().source
    (root / "source-pdf").mkdir(exist_ok=True)
    (root / "full-text").mkdir(exist_ok=True)
    editions = [edition for edition in records() if edition[0] in MATH_EDITIONS]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for result in pool.map(lambda edition: convert(root, edition), editions):
            print(*result)
