"""Read the required edition-rights records from the official Gutenberg RDF feed."""
import argparse
import json
from pathlib import Path
import re
import tarfile
import xml.etree.ElementTree as ET

from tools.acquire_library_expansion import records


def verify(root):
    requested = {key.removeprefix("pg-") for key, _ in records() if key.startswith("pg-")}
    results = {}
    with tarfile.open(root / "rdf-files.tar.bz2", mode="r|bz2") as feed:
        for entry in feed:
            match = re.search(r"/pg([0-9]+)\.rdf$", entry.name)
            if not match or match[1] not in requested or not entry.isfile():
                continue
            with feed.extractfile(entry) as record:
                parsed = ET.parse(record)
            rights = parsed.findtext(".//{http://purl.org/dc/terms/}rights")
            results[match[1]] = {"rights": rights}
            if len(results) == len(requested):
                break
    if results.keys() != requested:
        raise ValueError(f"Missing official rights records for {sorted(requested - results.keys())}.")
    if any(row["rights"] != "Public domain in the USA." for row in results.values()):
        raise ValueError("One or more editions lack the required Gutenberg rights designation.")
    (root / "official-gutenberg-rights.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
    print(f"Verified public-domain rights for {len(results)} Gutenberg editions.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    verify(parser.parse_args().source)
