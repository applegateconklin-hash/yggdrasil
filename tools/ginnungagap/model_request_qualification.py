"""Measure complete synthetic Ollama wire requests with the verified installed tokenizer."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.ginnungagap import demo
from tools.ginnungagap.model_context_qualification import installed_vocab, run_probe
from yggdrasil.actions import schema
from yggdrasil.model_context_budget import fit_request
from yggdrasil.simulation import SYSTEM
from yggdrasil.world_manager import default_model_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-blob", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fixture-dir", type=Path,
                        help="Write synthetic full-request fixtures for later approved inference")
    args = parser.parse_args()
    vocab, model_identity = installed_vocab(args.model_blob.resolve(), args.manifest.resolve())
    captured = []
    with tempfile.TemporaryDirectory(prefix="ygg-046-06c-request-") as temporary:
        demo.main(Path(temporary) / "demo.json", observation_sink=captured)
    settings = default_model_settings()
    texts = []
    samples = []
    requests = {}
    for item in captured:
        observation = json.loads(item["text"])
        if item["name"] == "project_continuity_after_unrelated_activity":
            continuity = observation["computer"]["project_continuity"]
            project = continuity["active_project"]
            if not (project["id"] and project["authored_purpose"]
                    and continuity["current_revision_id"] and continuity["last_edited_file"]
                    and continuity["saved_progress"] and observation["choices"]):
                raise RuntimeError("Required project continuity was lost during context budgeting")
        actions = schema(observation["choices"])
        request = {"model": "qwen3.8:27b",
                   "messages": [{"role": "system", "content": SYSTEM},
                                {"role": "user", "content": item["text"]}],
                   "stream": False, "think": settings["thinking"], "format": actions,
                   "keep_alive": "2m", "options": {"num_ctx": settings["context"],
                                                   "num_predict": settings["tokens"],
                                                   "temperature": settings["temperature"]}}
        requests[item["name"]] = request
        wire = json.dumps(request, ensure_ascii=False).encode("utf-8")
        parts = {"system": SYSTEM, "observation": item["text"],
                 "format_schema": json.dumps(actions, ensure_ascii=False),
                 "wire_json": wire.decode("utf-8")}
        for key, value in parts.items():
            texts.append({"name": item["name"] + ":" + key, "text": value})
        samples.append({"name": item["name"], "wire_bytes": len(wire),
                        "wire_sha256": hashlib.sha256(wire).hexdigest(),
                        "schema_choice_count": len(observation["choices"]),
                        "configured_context_tokens": settings["context"],
                        "configured_output_tokens": settings["tokens"]})
    probe = run_probe(vocab, texts)
    counts = {part["name"]: part["token_count"] for part in probe["observations"]}
    for sample in samples:
        sample["token_counts"] = {key: counts[sample["name"] + ":" + key]
                                  for key in ("system", "observation", "format_schema", "wire_json")}
        sample["wire_plus_output_tokens"] = sample["token_counts"]["wire_json"] + settings["tokens"]
        sample["wire_plus_output_fits_context"] = sample["wire_plus_output_tokens"] <= settings["context"]
        if not sample["wire_plus_output_fits_context"]:
            raise RuntimeError(f"Synthetic model request exceeds configured context: {sample['name']}")
        original = next(item for item in captured if item["name"] == sample["name"])
        request = {"model": "qwen3.8:27b",
                   "messages": [{"role": "system", "content": SYSTEM},
                                {"role": "user", "content": original["text"]}],
                   "stream": False, "think": settings["thinking"],
                   "format": schema(json.loads(original["text"])["choices"]),
                   "keep_alive": "2m", "options": {"num_ctx": settings["context"],
                                                "num_predict": settings["tokens"],
                                                "temperature": settings["temperature"]}}
        def count_wire(text):
            result = run_probe(vocab, [{"name": "full_wire_request", "text": text}])
            return result["observations"][0]["token_count"]
        _, budget_receipt = fit_request(request, count_wire, template_reserve=128)
        sample["deterministic_budget"] = budget_receipt
        if budget_receipt["wire_tokens"] + settings["tokens"] + 128 > settings["context"]:
            raise RuntimeError("Deterministic request budget exceeded the context")
        if sample["name"] == "project_continuity_after_unrelated_activity":
            stressed = json.loads(request["messages"][1]["content"])
            stressed["activity_summary"] = "Optional observation history. " * 400
            request["messages"][1]["content"] = json.dumps(
                stressed, ensure_ascii=False, separators=(",", ":"))
            fitted, stress_receipt = fit_request(request, count_wire, template_reserve=128)
            recovered = json.loads(fitted["messages"][1]["content"])
            if ("activity_summary" not in stress_receipt["removed"]
                    or recovered["computer"]["project_continuity"] !=
                    stressed["computer"]["project_continuity"]
                    or set(recovered["choices"]) != set(stressed["choices"])):
                raise RuntimeError("Tokenizer-backed stress pruning lost required continuity")
            sample["oversized_optional_history_stress"] = stress_receipt
    report = {"contract": "YGG-046-06C-MODEL-REQUEST-1", "synthetic": True,
              "model": model_identity,
              "chat_template_source": {"metadata_key": "tokenizer.chat_template",
                  "sha256": model_identity["chat_template_sha256"],
                  "characters": model_identity["chat_template_characters"],
                  "source_verified_against_model_layer": True,
                  "offline_render_verified": False},
              "samples": samples,
              "serialization": "Python json.dumps(..., ensure_ascii=False) of Ollama /api/chat payload",
              "deterministic_budget": "Exact GGUF tokenizer over fitted wire JSON, 128-token provisional chat-template reserve",
              "limits": ["Wire JSON token counts include system text, observation/history/computer state, "
                         "action schema, options and configured output allowance.",
                         "The installed model's exact GGUF chat-template source is hash-verified, but Ollama's rendered prompt is not measured.",
                         "No model weights were loaded for inference and no GPU was used."]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.fixture_dir is not None:
        args.fixture_dir.mkdir(parents=True, exist_ok=True)
        for name, request in requests.items():
            observation = json.loads(request["messages"][1]["content"])
            continuity = observation.get("computer", {}).get("project_continuity", {})
            fixture = {"contract": "YGG-046-06C-REAL-MODEL-FIXTURE-1", "synthetic": True,
                       "model_layer_sha256": model_identity["model_layer_sha256"],
                       "request": request,
                       "assertions": {"allowed_choice_keys": sorted(observation["choices"]),
                                      "active_project": continuity.get("active_project"),
                                      "current_revision_id": continuity.get("current_revision_id"),
                                      "last_edited_file": continuity.get("last_edited_file"),
                                      "saved_progress": continuity.get("saved_progress")},
                       "qualification_status": "prepared_only_no_inference"}
            (args.fixture_dir / f"{name}.json").write_text(
                json.dumps(fixture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"samples": samples}))


if __name__ == "__main__":
    main()
