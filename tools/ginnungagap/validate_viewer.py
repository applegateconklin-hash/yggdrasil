"""Dependency-free structural check for the isolated Ginnungagap HTML artifact."""
from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import sys


class ViewerParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.text = []
        self.external_resources = []
        self.svg_labels = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        self.tags.append(tag)
        if tag == "svg":
            self.svg_labels.append(attributes.get("aria-label", ""))
        for name in ("href", "src"):
            value = attributes.get(name, "").strip().lower()
            if value.startswith(("http:", "https:", "//", "data:")):
                self.external_resources.append({"tag": tag, "attribute": name, "value": value})

    def handle_data(self, data):
        self.text.append(data)


def validate(path: Path) -> dict:
    markup = path.read_text(encoding="utf-8")
    parser = ViewerParser()
    parser.feed(markup)
    parser.close()
    text = " ".join(" ".join(parser.text).split())
    required_text = ("Ginnungagap — VOID", "World and resident position", "Runtime and current work",
                     "Initial room objects", "Capabilities", "Pending input", "Pending correspondence")
    missing = [item for item in required_text if item not in text]
    if not markup.lstrip().lower().startswith("<!doctype html>"):
        missing.append("HTML5 doctype")
    if "name=\"viewport\"" not in markup:
        missing.append("responsive viewport metadata")
    css = markup.lower()
    if "grid-template-columns:minmax(0,2fr) minmax(0,1fr)" not in css or "min-width:0" not in css:
        missing.append("shrinkable responsive grid tracks")
    if "white-space:pre-wrap" not in css or "overflow-wrap:anywhere" not in css:
        missing.append("long capability text wrapping")
    if "<script" in markup.lower() or "<iframe" in markup.lower():
        missing.append("no script or iframe")
    if len(parser.svg_labels) != 1 or "GINNUNGAGAP world map" not in parser.svg_labels[0]:
        missing.append("accessible SVG world map label")
    if parser.external_resources:
        missing.append("no external resource references")
    if missing:
        raise ValueError("Viewer structural checks failed: " + ", ".join(missing))
    return {"schema": 1, "artifact": path.name, "synthetic": True,
            "static_html_parse": "passed", "responsive_viewport": True,
            "shrinkable_grid_tracks": True, "long_text_wrap": True,
            "accessible_map_label": parser.svg_labels[0], "required_sections": 5,
            "external_resource_references": 0, "scripts": 0, "iframes": 0,
            "browser_rendered": False}


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        raise SystemExit("usage: python -m tools.ginnungagap.validate_viewer INPUT.html OUTPUT.json")
    result = validate(Path(args[0]))
    Path(args[1]).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
