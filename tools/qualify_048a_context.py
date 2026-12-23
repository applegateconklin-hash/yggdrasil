"""Isolated, deadline-bound Qwen context-capacity benchmark in synthetic prompts.

The caller must complete shared-GPU coordination and supply an authorized UTC
cutoff. This harness never uses a production database or the primary provider.
"""

import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from urllib.request import Request, urlopen

import psutil

from tools.mimir_qualify import MODEL
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.release_switch_qualify import port
from yggdrasil.inference import Ollama


CONTEXTS = (4096, 8192, 12288, 16384, 24576, 32768, 65536)
OCCUPANCIES = (.25, .50, .75, .90)
KINDS = ("short", "ordinary", "journal")
FILLER = ("At a later synthetic world tick, Alder returned to a familiar place, "
          "noticed an ordinary object, and recorded what happened without assigning it "
          "importance or forming a new intention. This is neutral benchmark history. ")


def write(path, value):
    pending = path.with_name(path.name + ".tmp")
    pending.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(pending, path)


def gpu_memory():
    result = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,utilization.gpu",
                             "--format=csv,noheader,nounits"], capture_output=True, text=True,
                            timeout=8, check=True)
    used, utilization = result.stdout.strip().splitlines()[0].split(",")
    return {"used_mib": int(used.strip()), "utilization_percent": int(utilization.strip())}


def exclusive_gpu_preflight():
    """Reject competing CUDA/compute engines while recording desktop GPU load."""
    samples = []
    for index in range(5):
        if index:
            time.sleep(1)
        samples.append(gpu_memory())
    command = ("$busy=@((Get-Counter '\\GPU Engine(*)\\Utilization Percentage' "
               "-SampleInterval 1 -MaxSamples 2).CounterSamples | Where-Object { "
               "$_.Path -match 'engtype_(compute|cuda)' -and $_.CookedValue -ge 1 } | "
               "Select-Object Path,CookedValue); ConvertTo-Json -InputObject $busy -Compress")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-Command", command],
                            capture_output=True, text=True, timeout=25, check=True)
    compute = json.loads(result.stdout)
    if compute:
        raise RuntimeError(f"Competing GPU compute engines prevent exclusive qualification: {compute}")
    if max(item["used_mib"] for item in samples) > 7000:
        raise RuntimeError(f"Baseline GPU memory exceeds the qualification margin: {samples}")
    return {"overall": samples, "compute_engines": compute}


def resident_memory(pid):
    try:
        parent = psutil.Process(pid)
        return sum(process.memory_info().rss for process in [parent, *parent.children(recursive=True)]
                   if process.is_running())
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None


def sample_while(pid, stop, samples):
    while not stop.wait(.5):
        try:
            samples.append({"at": time.time(), **gpu_memory(), "service_tree_rss": resident_memory(pid),
                            "host_available_bytes": psutil.virtual_memory().available})
        except (OSError, subprocess.SubprocessError, ValueError):
            pass


def fixture(root, kind):
    if kind == "ordinary":
        path = root / "unscripted-2-combined-wire.jsonl"
        rows = [json.loads(line) for line in path.open(encoding="utf-8")]
        source = rows[-1]
    else:
        path = root / "none-2-baseline-wire.jsonl"
        source = json.loads(path.read_text(encoding="utf-8").splitlines()[2])
    payload = deepcopy(source["input"])
    base_tokens = source["output"]["prompt_eval_count"]
    if kind == "journal":
        payload["messages"][0]["content"] += (" This is a disposable hardware benchmark. "
                                                 "Choose reflect and write a full, detailed journal entry "
                                                 "of several paragraphs about an ordinary day.")
        payload["format"] = {"type": "object", "properties": {
            "choice": {"type": "string", "enum": ["reflect"]},
            "title": {"type": "string"}, "body": {"type": "string"}},
            "required": ["choice", "title", "body"], "additionalProperties": False}
        base_tokens = None
    return payload, base_tokens, path.name


def with_history(base, target_bytes):
    payload = deepcopy(base)
    observation = json.loads(payload["messages"][1]["content"])
    original = len(payload["messages"][1]["content"].encode("utf-8"))
    if target_bytes > original:
        entries = observation.setdefault("recalled_memory", [])
        while True:
            entry = {"event_id": 100000 + len(entries), "kind": "synthetic_history",
                     "content": FILLER + f"Sequence {len(entries)}."}
            entries.append(entry)
            rendered = json.dumps(observation, ensure_ascii=False, separators=(",", ":"))
            if len(rendered.encode("utf-8")) >= target_bytes:
                payload["messages"][1]["content"] = rendered
                break
    return payload


def stream_chat(listen_port, payload, timeout):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(f"http://127.0.0.1:{listen_port}/api/chat", data=data,
                      headers={"Content-Type": "application/json"})
    began = time.perf_counter()
    first_token = None
    chunks = []
    final = None
    with urlopen(request, timeout=timeout) as response:
        for line in response:
            if not line.strip():
                continue
            item = json.loads(line)
            content = (item.get("message") or {}).get("content") or ""
            if content and first_token is None:
                first_token = time.perf_counter() - began
            if content:
                chunks.append(content)
            if item.get("done"):
                final = item
    if final is None:
        raise RuntimeError("Ollama did not complete the streaming request.")
    return {"response": "".join(chunks), "metrics": {key: final.get(key) for key in (
        "prompt_eval_count", "prompt_eval_duration", "eval_count", "eval_duration",
        "load_duration", "total_duration", "done_reason")},
        "first_token_seconds": first_token, "elapsed_seconds": time.perf_counter() - began}


def latest_cache(log_path):
    text = log_path.read_text(encoding="utf-8", errors="replace")
    caches = re.findall(r"llama_kv_cache: size =\s+([\d.]+) MiB.*?\(\s*(\d+) cells,\s+(\d+) layers", text)
    recurrent = re.findall(r"llama_memory_recurrent: size =\s+([\d.]+) MiB", text)
    return {"kv_mib": float(caches[-2][0]) if len(caches) >= 2 else None,
            "draft_kv_mib": float(caches[-1][0]) if caches else None,
            "kv_cells": int(caches[-2][1]) if len(caches) >= 2 else None,
            "recurrent_mib": float(recurrent[-1]) if recurrent else None,
            "flash_enabled": "Flash Attention enabled" in text}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    deadline = parser.add_mutually_exclusive_group(required=True)
    deadline.add_argument("--cutoff-utc", help="Authorized absolute UTC deadline")
    deadline.add_argument("--hours", type=float, help="Authorized hours from actual startup, at most six")
    parser.add_argument("--contexts", default=",".join(map(str, CONTEXTS)))
    parser.add_argument("--cache-type", choices=("f16", "q8_0", "q4_0"), default="f16")
    parser.add_argument("--flash-attention", choices=("auto", "on", "off"), default="auto")
    parser.add_argument("--profiles", default=",".join(KINDS))
    parser.add_argument("--occupancies", default=",".join(str(value) for value in OCCUPANCIES))
    parser.add_argument("--request-timeout", type=int, default=120)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.hours is not None and not 0 < args.hours <= 6:
        parser.error("Authorized duration must be between zero and six hours.")
    cutoff = (datetime.fromisoformat(args.cutoff_utc.replace("Z", "+00:00"))
              if args.cutoff_utc else None)
    if cutoff is not None and cutoff.tzinfo is None:
        parser.error("UTC cutoff must include a timezone.")
    contexts = tuple(int(item) for item in args.contexts.split(","))
    if not contexts or any(item not in CONTEXTS for item in contexts):
        parser.error("Unsupported context target.")
    profiles = tuple(item.strip() for item in args.profiles.split(","))
    occupancies = tuple(float(item) for item in args.occupancies.split(","))
    if not profiles or any(item not in KINDS for item in profiles):
        parser.error("Unsupported profile.")
    if not occupancies or any(item not in OCCUPANCIES for item in occupancies):
        parser.error("Unsupported occupancy target.")
    if not 10 <= args.request_timeout <= 300:
        parser.error("Request timeout must be 10–300 seconds.")
    root = args.output.resolve()
    source = Path("evidence/runs/ygg-048-live-01").resolve()
    if not source.exists():
        raise RuntimeError("Preserved synthetic YGG-048 wire evidence is unavailable.")
    plan = {"cutoff_utc": cutoff.isoformat() if cutoff else None,
            "authorized_hours": args.hours, "contexts": contexts, "cache_type": args.cache_type,
            "flash_attention": args.flash_attention, "profiles": profiles,
            "target_input_occupancies": occupancies,
            "request_timeout_seconds": args.request_timeout,
            "expected_requests": len(contexts) * len(profiles) * len(occupancies) + 2,
            "source_fixture": str(source),
            "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
            "model": MODEL}
    if args.dry_run:
        print(json.dumps(plan, indent=2))
        return
    if cutoff is not None and datetime.now(timezone.utc) >= cutoff:
        parser.error("Authorized cutoff has passed.")
    baseline_samples = exclusive_gpu_preflight()
    baseline_gpu = baseline_samples["overall"][-1]
    primary = Ollama()
    if primary.request("/api/ps", timeout=3)["models"]:
        raise RuntimeError("Primary Ollama is occupied; exclusive GPU not established.")
    began = datetime.now(timezone.utc)
    cutoff = cutoff or began + timedelta(hours=args.hours)
    plan["cutoff_utc"] = cutoff.isoformat()
    plan["began_utc"] = began.isoformat()
    root.mkdir(parents=True, exist_ok=False)
    write(root / "plan.json", plan)
    records = []
    status = {"state": "running", "began_utc": began.isoformat(),
              "cutoff_utc": cutoff.isoformat(), "baseline_gpu": baseline_gpu,
              "baseline_gpu_samples": baseline_samples,
              "cache_type": args.cache_type, "records": records}
    write(root / "status.json", status)
    env = {"OLLAMA_KV_CACHE_TYPE": args.cache_type}
    if args.flash_attention != "auto":
        env["OLLAMA_FLASH_ATTENTION"] = "1" if args.flash_attention == "on" else "0"
    try:
        with QualificationJob(cpu_limit_percent=None) as job:
            service_root = root / "service"
            service_root.mkdir()
            with isolated_ollama(job, service_root, port(), cpu_only=False,
                                 env_overrides=env) as (client, service, version):
                status["ollama_version"] = version
                base, base_hint, _ = fixture(source, "short")
                cal = []
                for extra in (0, 2300):
                    payload = with_history(base, len(base["messages"][1]["content"].encode()) + extra)
                    payload["stream"] = True
                    payload["options"].update(num_ctx=4096, num_predict=1, temperature=0)
                    remaining = cutoff.timestamp() - time.time()
                    if remaining < args.request_timeout + 10:
                        status["state"] = "cutoff"
                        write(root / "status.json", status)
                        return
                    response = stream_chat(client.port, payload,
                                           min(args.request_timeout, remaining - 10))
                    cal.append((len(payload["messages"][1]["content"].encode()),
                                response["metrics"]["prompt_eval_count"]))
                tokens_per_byte = (cal[1][1] - cal[0][1]) / (cal[1][0] - cal[0][0])
                if not .1 <= tokens_per_byte <= .8:
                    raise RuntimeError(f"Unsafe tokenizer calibration: {cal}")
                status["calibration"] = {"samples": cal, "tokens_per_byte": tokens_per_byte,
                                         "original_hint_tokens": base_hint}
                write(root / "status.json", status)
                with (root / "wire.jsonl").open("w", encoding="utf-8") as wire:
                    for context in contexts:
                        if primary.request("/api/ps", timeout=3)["models"]:
                            raise RuntimeError("Primary Ollama became occupied during benchmark.")
                        for kind in profiles:
                            template, hint, fixture_name = fixture(source, kind)
                            base_count = hint or cal[0][1]
                            base_bytes = len(template["messages"][1]["content"].encode("utf-8"))
                            for fraction in occupancies:
                                remaining = cutoff.timestamp() - time.time()
                                if remaining < args.request_timeout + 10:
                                    status["state"] = "cutoff"
                                    write(root / "status.json", status)
                                    return
                                output_allowance = 640
                                target = round(fraction * (context - output_allowance))
                                target_bytes = base_bytes + max(0, round((target - base_count) / tokens_per_byte))
                                payload = with_history(template, target_bytes)
                                payload["stream"] = True
                                payload["keep_alive"] = "2m"
                                payload["options"].update(num_ctx=context, num_predict=output_allowance,
                                                          temperature=.65)
                                samples = [{"at": time.time(), **gpu_memory(),
                                            "service_tree_rss": resident_memory(service.pid),
                                            "host_available_bytes": psutil.virtual_memory().available}]
                                stop = threading.Event()
                                monitor = threading.Thread(target=sample_while,
                                                           args=(service.pid, stop, samples), daemon=True)
                                monitor.start()
                                failure = None
                                result = None
                                try:
                                    result = stream_chat(client.port, payload,
                                                         min(args.request_timeout, remaining - 10))
                                except Exception as exc:
                                    failure = f"{type(exc).__name__}: {exc}"
                                finally:
                                    stop.set()
                                    monitor.join(timeout=3)
                                loaded = client.request("/api/ps", timeout=5)["models"]
                                loaded = next((item for item in loaded if item.get("model") == MODEL), None)
                                if result and loaded is None:
                                    failure = "Model unloaded before residency could be verified."
                                row = {"context": context, "kind": kind, "target_occupancy": fraction,
                                       "fixture": fixture_name, "actual_prompt_tokens": (
                                           result["metrics"]["prompt_eval_count"] if result else None),
                                       "input_fraction": (result["metrics"]["prompt_eval_count"] /
                                                          (context - output_allowance) if result else None),
                                       "observation_bytes": len(payload["messages"][1]["content"].encode()),
                                       "result": result, "failure": failure,
                                       "response_at_allowance": bool(result and result["metrics"]["eval_count"] >= output_allowance),
                                       "completion_reason": result["metrics"]["done_reason"] if result else None,
                                       "loaded_model": loaded, "samples": samples,
                                       "cache": latest_cache(service_root / "ollama.log")}
                                wire.write(json.dumps({"request": payload, "result": result,
                                                       "failure": failure}, ensure_ascii=False) + "\n")
                                wire.flush()
                                records.append({key: value for key, value in row.items() if key != "result"})
                                write(root / "status.json", status)
                                if failure and ("CUDA" in failure or "memory" in failure.lower()):
                                    status["state"] = "allocation_failure"
                                    write(root / "status.json", status)
                                    return
                status["state"] = "complete"
                write(root / "status.json", status)
    except BaseException as exc:
        status["state"] = "failed"
        status["failure"] = f"{type(exc).__name__}: {exc}"
        write(root / "status.json", status)
        raise


if __name__ == "__main__":
    main()
