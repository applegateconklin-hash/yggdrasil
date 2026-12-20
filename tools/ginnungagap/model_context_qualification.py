"""Tokenize synthetic Ginnungagap observations with the installed model's GGUF vocabulary."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import gguf

from tools.ginnungagap import demo
from yggdrasil.world_manager import default_model_settings


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def field(reader: gguf.GGUFReader, key: str):
    return reader.fields[key].contents() if key in reader.fields else None


def installed_vocab(model_path: Path, manifest_path: Path) -> tuple[dict, dict]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    model_layer = next((item for item in manifest.get("layers", [])
                        if item.get("mediaType") == "application/vnd.ollama.image.model"), None)
    if not model_layer or not isinstance(model_layer.get("digest"), str):
        raise ValueError("Ollama manifest has no model-layer digest")
    digest = model_layer["digest"].removeprefix("sha256:")
    if model_path.name != f"sha256-{digest}":
        raise ValueError("GGUF path does not match the model-layer digest in its Ollama manifest")
    if model_path.stat().st_size != model_layer.get("size"):
        raise ValueError("GGUF file size does not match the Ollama manifest")
    started = time.perf_counter()
    actual_digest = sha256_file(model_path)
    hash_seconds = round(time.perf_counter() - started, 3)
    if actual_digest != digest:
        raise ValueError("GGUF model blob failed its content-address digest check")

    reader = gguf.GGUFReader(model_path, "r")
    vocab = {
        "model": field(reader, "tokenizer.ggml.model"),
        "pre": field(reader, "tokenizer.ggml.pre"),
        "tokens": field(reader, "tokenizer.ggml.tokens"),
        "merges": field(reader, "tokenizer.ggml.merges"),
        "token_type": field(reader, "tokenizer.ggml.token_type"),
        "add_bos_token": field(reader, "tokenizer.ggml.add_bos_token"),
        "add_eos_token": field(reader, "tokenizer.ggml.add_eos_token"),
        "bos_token_id": field(reader, "tokenizer.ggml.bos_token_id"),
        "eos_token_id": field(reader, "tokenizer.ggml.eos_token_id"),
        "unknown_token_id": field(reader, "tokenizer.ggml.unknown_token_id"),
        "padding_token_id": field(reader, "tokenizer.ggml.padding_token_id"),
        "cls_token_id": field(reader, "tokenizer.ggml.cls_token_id"),
        "sep_token_id": field(reader, "tokenizer.ggml.sep_token_id"),
        "add_space_prefix": field(reader, "tokenizer.ggml.add_space_prefix"),
        "remove_extra_whitespaces": field(reader, "tokenizer.ggml.remove_extra_whitespaces"),
    }
    chat_template = field(reader, "tokenizer.chat_template")
    if not isinstance(chat_template, str) or not chat_template:
        raise ValueError("Verified model layer has no usable tokenizer.chat_template")
    if vocab["model"] != "gpt2" or vocab["pre"] != "qwen35":
        raise ValueError(f"Unsupported or unexpected GGUF tokenizer family: {vocab['model']}/{vocab['pre']}")
    if (not isinstance(vocab["tokens"], list) or not isinstance(vocab["merges"], list)
            or not isinstance(vocab["token_type"], list)):
        raise ValueError("GGUF tokenizer vocabulary, merge list or token types are missing")
    identity = {"model": "qwen3.8:27b", "model_layer_sha256": digest,
                "model_layer_size_bytes": model_path.stat().st_size,
                "model_file_sha256_verified": actual_digest,
                "model_blob_sha256_seconds": hash_seconds,
                "chat_template_sha256": hashlib.sha256(chat_template.encode("utf-8")).hexdigest(),
                "chat_template_characters": len(chat_template),
                "gguf_tokenizer_model": vocab["model"], "gguf_pretokenizer": vocab["pre"],
                "vocabulary_size": len(vocab["tokens"]), "merge_count": len(vocab["merges"]),
                "bos_token_id": vocab["bos_token_id"], "add_bos_token": vocab["add_bos_token"]}
    return vocab, identity


def run_probe(vocab: dict, texts: list[dict]) -> dict:
    root = Path(__file__).resolve().parents[2]
    runtime = root / "resident_compute" / ".runtime"
    rust_home = root / "resident_compute" / ".toolchain"
    cargo_home = rust_home / "cargo"
    env = os.environ.copy()
    env["RUSTUP_HOME"] = str(rust_home / "rustup")
    env["CARGO_HOME"] = str(cargo_home)
    env["CARGO_TARGET_DIR"] = str(runtime / "tokenizer-cargo-target")
    with tempfile.TemporaryDirectory(prefix="ygg-046-06b-tokenizer-") as temporary:
        input_path = Path(temporary) / "model-vocab-and-observations.json"
        input_path.write_text(json.dumps({"vocab": vocab, "texts": texts}, ensure_ascii=True,
                                         separators=(",", ":")), encoding="utf-8")
        command = [str(cargo_home / "bin" / "cargo.exe"), "run", "--locked", "--release",
                   "--manifest-path", str(root / "tools" / "ginnungagap" / "tokenizer_probe" / "Cargo.toml"),
                   "--", str(input_path)]
        result = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True, timeout=300)
        if result.returncode:
            raise RuntimeError("GGUF tokenizer probe failed: " + result.stderr[-3000:])
        line = next((item for item in reversed(result.stdout.splitlines()) if item.startswith("{")), None)
        if line is None:
            raise RuntimeError("GGUF tokenizer probe returned no JSON receipt")
        return json.loads(line)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-blob", type=Path, required=True,
                        help="Content-addressed qwen3.8:27b GGUF model blob; read-only")
    parser.add_argument("--manifest", type=Path, required=True,
                        help="Matching Ollama qwen3.8:27b manifest; read-only")
    parser.add_argument("--output", type=Path, required=True,
                        help="Synthetic token-count report destination")
    args = parser.parse_args()

    vocab, identity = installed_vocab(args.model_blob.resolve(), args.manifest.resolve())
    captured: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="ygg-046-06b-demo-report-") as temporary:
        demo.main(Path(temporary) / "synthetic-demo.json", observation_sink=captured)
    if len(captured) != 2:
        raise RuntimeError(f"Expected 2 synthetic observations, captured {len(captured)}")
    probe = run_probe(vocab, captured)
    settings = default_model_settings()
    token_count_by_name = {item["name"]: item["token_count"] for item in probe["observations"]}
    observations = []
    context = settings["context"]
    output_tokens = settings["tokens"]
    prompt_reserve_tokens = 1024
    for item in captured:
        encoded_bytes = item["text"].encode("utf-8")
        token_count = token_count_by_name[item["name"]]
        observations.append({"name": item["name"], "utf8_bytes": len(encoded_bytes),
            "sha256": hashlib.sha256(encoded_bytes).hexdigest(),
            "qwen_token_count": token_count,
            "plus_configured_output_tokens": token_count + output_tokens,
            "plus_output_fits_configured_context": token_count + output_tokens <= context,
            "plus_existing_1024_token_prompt_reserve_fits_context":
                token_count + output_tokens + prompt_reserve_tokens <= context})
    report = {"schema": 1, "contract": "YGG-046-06B-MODEL-CONTEXT-TOKENS-001",
        "synthetic": True, "model": identity,
        "tokenizer_implementation": {"crate": "splintr", "version": "0.22.2",
            "source": "crates.io", "license": "MIT", "input": "exact tokenizer.ggml.* GGUF metadata",
            "GGUF_reader": "gguf==0.19.0 (PyPI)",
            "backend": probe["tokenizer_backend"], "vocabulary_size": probe["vocabulary_size"],
            "merge_count": probe["merge_count"], "add_bos_token": probe["add_bos_token"]},
        "configured_profile": {"context_tokens": settings["context"],
            "output_tokens": output_tokens,
            "existing_unmeasured_prompt_reserve_tokens": prompt_reserve_tokens},
        "observations": observations,
        "limits": ["Counts cover serialized observation JSON, including the model's tokenizer policy.",
            "Counts exclude the model system prompt, action schema and Ollama chat template.",
            "This is exact tokenization only; no Ollama process, weight load, inference or GPU was used.",
            "It is not actual model qualification or a claim that the entire request fits the context."]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = args.output.with_suffix(args.output.suffix + ".tmp")
    temporary_output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary_output.replace(args.output)
    print(json.dumps({"report": str(args.output.resolve()), "model_sha256": identity["model_layer_sha256"],
                      "observations": observations, "tokenizer_backend": probe["tokenizer_backend"]}, indent=2))


if __name__ == "__main__":
    main()
