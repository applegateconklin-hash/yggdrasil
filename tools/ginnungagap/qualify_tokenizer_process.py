"""Compare persistent offline token counts with the published full-request fixtures."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.ginnungagap.tokenizer_process import TokenizerProcess, TokenizerUnavailable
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
    result = {"contract": "YGG-046-06C-PERSISTENT-TOKENIZER-1", "synthetic": True,
              "model_layer_sha256": baseline["model"]["model_layer_sha256"],
              "vocab_sha256": args.vocab_sha256, "backend": backend,
              "startup_seconds": round(startup, 6), "measurements": measurements,
              "worker_exit_code": exit_code, "digest_mismatch_rejected": digest_mismatch_rejected,
              "post_close_rejected": post_close_rejected,
              "model_inference": False, "gpu": False}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
