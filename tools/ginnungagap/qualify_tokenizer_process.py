"""Compare persistent offline token counts with the published full-request fixtures."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.ginnungagap.tokenizer_process import TokenizerProcess, TokenizerUnavailable
from tools.ginnungagap.budgeted_provider import BudgetedOllama
from yggdrasil.inference import InferenceError
from yggdrasil.model_context_budget import fit_request, wire_text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe-exe", type=Path, required=True)
    parser.add_argument("--vocab", type=Path, required=True)
    parser.add_argument("--vocab-sha256", required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    expected = {item["name"]: item for item in baseline["samples"]}
    measurements = []
    try:
        TokenizerProcess(args.probe_exe, args.vocab, "0" * 64)
    except TokenizerUnavailable:
        digest_mismatch_rejected = True
    else:
        raise RuntimeError("Tokenizer accepted a mismatched vocabulary digest")
    started = time.perf_counter()
    with TokenizerProcess(args.probe_exe, args.vocab, args.vocab_sha256) as counter:
        startup = time.perf_counter() - started
        worker = counter.process
        for name, item in expected.items():
            fixture = json.loads((args.fixtures / f"{name}.json").read_text(encoding="utf-8"))
            if fixture["model_layer_sha256"] != baseline["model"]["model_layer_sha256"]:
                raise RuntimeError("Fixture model layer does not match baseline")
            request = fixture["request"]
            before = time.perf_counter()
            actual = counter(wire_text(request))
            count_seconds = time.perf_counter() - before
            if actual != item["token_counts"]["wire_json"]:
                raise RuntimeError(f"Persistent tokenizer disagrees for {name}: {actual}")
            fitted, receipt = fit_request(request, counter, template_reserve=128)
            if receipt["wire_tokens"] > receipt["limit"]:
                raise RuntimeError("Fitted request exceeds its token budget")
            observation = json.loads(fitted["messages"][1]["content"])
            assertions = fixture["assertions"]
            continuity = observation.get("computer", {}).get("project_continuity", {})
            if (sorted(observation["choices"]) != assertions["allowed_choice_keys"]
                    or continuity.get("active_project") != assertions["active_project"]
                    or continuity.get("current_revision_id") != assertions["current_revision_id"]
                    or continuity.get("last_edited_file") != assertions["last_edited_file"]
                    or continuity.get("saved_progress") != assertions["saved_progress"]):
                raise RuntimeError("Required synthetic request facts changed")
            measurements.append({"name": name, "wire_tokens": actual,
                                 "count_seconds": round(count_seconds, 6),
                                 "fitted_wire_tokens": receipt["wire_tokens"],
                                 "removed": receipt["removed"]})
        fixture = json.loads((args.fixtures / "project_continuity_after_unrelated_activity.json")
                             .read_text(encoding="utf-8"))
        request = fixture["request"]
        provider = BudgetedOllama.from_counter(
            counter, port=11434,
            model_layer_sha256=baseline["model"]["model_layer_sha256"])
        chat_requests = []
        def fake_request(path, payload=None, **_kwargs):
            if path == "/api/show":
                return {"model_info": {"synthetic": True},
                        "modelfile": "FROM C:/fixture/blobs/sha256-" +
                        baseline["model"]["model_layer_sha256"],
                        "thinking": {"values": ["low"]}}
            if path == "/api/chat":
                chat_requests.append(payload)
                return {"done": True, "message": {"content": '{"choice":"idle"}'}}
            raise RuntimeError("Unexpected provider request")
        config = {"model": request["model"], "context": request["options"]["num_ctx"],
                  "tokens": request["options"]["num_predict"], "timeout": 120,
                  "temperature": request["options"]["temperature"], "thinking": request["think"]}
        with patch.object(provider.provider, "status", return_value={"reachable": True,
                                                                      "models": [request["model"]]}), \
             patch.object(provider.provider, "request", side_effect=fake_request):
            provider.complete(request["messages"][0]["content"],
                              request["messages"][1]["content"], request["format"], config)
            if len(chat_requests) != 1 or counter(wire_text(chat_requests[0])) != expected[
                    "project_continuity_after_unrelated_activity"]["token_counts"]["wire_json"]:
                raise RuntimeError("Mock provider did not send the qualified fitted request")
            config["context"] = 200
            try:
                provider.complete(request["messages"][0]["content"],
                                  request["messages"][1]["content"], request["format"], config)
            except InferenceError:
                pass
            else:
                raise RuntimeError("Mock provider accepted an impossible context")
            if len(chat_requests) != 1:
                raise RuntimeError("Provider contacted mock chat for impossible context")
        backend = counter.backend
    exit_code = worker.poll()
    if exit_code != 0:
        raise RuntimeError(f"Tokenizer worker did not exit cleanly: {exit_code}")
    try:
        counter("after close")
    except TokenizerUnavailable:
        post_close_rejected = True
    else:
        raise RuntimeError("Tokenizer accepted a request after shutdown")
    with BudgetedOllama.from_assets(
            port=11434, model_layer_sha256=baseline["model"]["model_layer_sha256"],
            tokenizer_executable=args.probe_exe, vocabulary=args.vocab,
            vocabulary_sha256=args.vocab_sha256) as asset_provider:
        if asset_provider.provider.context_counter is not asset_provider.tokenizer:
            raise RuntimeError("Asset factory did not bind its persistent counter to Ollama.complete")
        asset_count = asset_provider.tokenizer(wire_text(request))
        if asset_count != expected["project_continuity_after_unrelated_activity"][
                "token_counts"]["wire_json"]:
            raise RuntimeError("Asset factory counter disagreed with the qualified complete request")
        asset_worker = asset_provider.tokenizer.process
    asset_worker_exit = asset_worker.poll()
    if asset_worker_exit != 0:
        raise RuntimeError(f"Asset-backed provider worker did not exit cleanly: {asset_worker_exit}")
    result = {"contract": "YGG-046-06C-PERSISTENT-TOKENIZER-1", "synthetic": True,
              "model_layer_sha256": baseline["model"]["model_layer_sha256"],
              "vocab_sha256": args.vocab_sha256, "backend": backend,
              "startup_seconds": round(startup, 6), "measurements": measurements,
              "worker_exit_code": exit_code, "digest_mismatch_rejected": digest_mismatch_rejected,
              "post_close_rejected": post_close_rejected,
              "mock_provider_qualified_request_sent": True,
              "mock_provider_impossible_request_rejected_before_chat": True,
              "asset_factory_bound_counter_to_complete": True,
              "asset_factory_request_tokens": asset_count,
              "asset_factory_worker_exit_code": asset_worker_exit,
              "model_inference": False, "gpu": False}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
