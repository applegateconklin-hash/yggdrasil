"""Prepare a digest-checked, project-local vocabulary for offline token counting."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.ginnungagap.model_context_qualification import installed_vocab


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-blob", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    vocab, model = installed_vocab(args.model_blob.resolve(), args.manifest.resolve())
    body = json.dumps({"model_layer_sha256": model["model_layer_sha256"], "vocab": vocab},
                      ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    destination = args.output.resolve()
    if ROOT not in destination.parents or ".runtime" not in destination.parts:
        raise ValueError("Tokenizer vocabulary must stay under a project-local .runtime directory")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".partial")
    temporary.write_bytes(body)
    temporary.replace(destination)
    print(json.dumps({"vocabulary": str(destination), "vocabulary_sha256": hashlib.sha256(body).hexdigest(),
                      "vocabulary_bytes": len(body), "model_layer_sha256": model["model_layer_sha256"],
                      "model_verified": True}))


if __name__ == "__main__":
    main()
