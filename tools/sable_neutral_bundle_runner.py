"""Guard-injected executor for a sealed Sable neutral-order request bundle.

This module deliberately has no command-line entry point and never creates GPU
authorization. A caller must supply the already-authorized Test Lab worker's
guard and an instrumented local provider. Offline preparation remains in
qualify_sable_neutral_order.py.
"""

from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import stat
import time

from yggdrasil.actions import schema as action_schema
from yggdrasil.simulation import SYSTEM


FORMAT = "sable-neutral-action-matched-preflight-v1"
EXPECTED_PROFILE = {"model": "qwen3.8:27b", "thinking": False,
                    "context": 4096, "output_tokens": 640, "temperature": 0.65}
CONDITIONS = {"existing_order", "neutral_order"}
RESTORE_MARGIN_SECONDS = 120
MAX_BUNDLE_BYTES = 32 * 1024 * 1024
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
APPROVED_SUMMARY_SHA256 = "eb81fabbdf693263ed29246d21db2de4f6a3d33cc3166e045d2bb5440507f54d"
APPROVED_REQUESTS_SHA256 = "f6a601771e452e2a20d95bb8f17d5e9c1893e689f49108548edf192b03cdfa09"
APPROVED_SOURCE_SNAPSHOT_SHA256 = "bd119a71808db702d24f0355bb38597e10a151e64f93067e204d0c12b241f90c"


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _reject_reparse_path(path):
    """Refuse any existing symlink/junction component in a private artifact path."""
    candidate = Path(path).absolute()
    chain = list(reversed(candidate.parents)) + [candidate]
    for item in chain:
        try:
            metadata = item.lstat()
        except FileNotFoundError:
            continue
        attributes = getattr(metadata, "st_file_attributes", 0)
        reparse = bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
        if item.is_symlink() or reparse:
            raise ValueError("Sable bundle and evidence paths cannot traverse symlinks or junctions.")


def validate_bundle(bundle_dir):
    """Verify hashes, six scenarios, and all 48 exact matched request pairs."""
    _reject_reparse_path(bundle_dir)
    root = Path(bundle_dir).resolve(strict=True)
    summary_path = root / "public-summary.json"
    request_path = root / "private-matched-requests.jsonl"
    if not summary_path.is_file() or not request_path.is_file():
        raise ValueError("Sealed Sable bundle is incomplete.")
    _reject_reparse_path(summary_path)
    _reject_reparse_path(request_path)
    raw = request_path.read_bytes()
    if len(raw) > MAX_BUNDLE_BYTES:
        raise ValueError("Sealed Sable request bundle exceeds the 32 MiB limit.")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if (summary.get("format") != FORMAT or summary.get("trial_executed") is not False
            or summary.get("inference_contacted") is not False):
        raise ValueError("Bundle is not an offline-prepared Sable matched bundle.")
    if summary.get("private_requests_sha256") != _sha(raw):
        raise ValueError("Sealed Sable request bundle hash does not match its summary.")
    if summary.get("profile") != EXPECTED_PROFILE:
        raise ValueError("Sealed Sable bundle model profile is unsupported or changed.")
    if set(summary.get("scenarios", {})) != {
            "fresh", "reading", "workshop", "project", "companion", "many_actions"}:
        raise ValueError("Sealed Sable bundle does not contain the six required states.")

    rows = []
    for line_number, line in enumerate(raw.splitlines(), 1):
        if not line:
            continue
        row = json.loads(line)
        request = row.get("request")
        if not isinstance(request, dict):
            raise ValueError(f"Sealed request {line_number} is malformed.")
        if row.get("request_sha256") != _sha(_canonical(request)):
            raise ValueError(f"Sealed request {line_number} hash is invalid.")
        if row.get("trial_executed") is not False:
            raise ValueError("Bundle already contains a request marked as executed.")
        if set(request) != {"model", "system", "observation", "output_schema", "options",
                            "observation_order", "decoder_enum_order", "presentation_seed"}:
            raise ValueError(f"Sealed request {line_number} has unsupported fields.")
        if request["model"] != EXPECTED_PROFILE["model"] or request["system"] != SYSTEM:
            raise ValueError(f"Sealed request {line_number} has an unsupported model or system prompt.")
        options = request["options"]
        if options != {"num_ctx": 4096, "num_predict": 640,
                       "temperature": 0.65, "seed": row.get("model_seed")}:
            raise ValueError(f"Sealed request {line_number} has changed model settings or seed.")
        observation = json.loads(request["observation"])
        choices = observation.get("choices")
        ids = list(choices) if isinstance(choices, dict) else []
        if (not ids or ids != request["observation_order"]
                or set(ids) != set(request["decoder_enum_order"])
                or len(ids) != len(set(ids))):
            raise ValueError(f"Sealed request {line_number} action order or legal set is invalid.")
        enum_choices = {key: choices[key] for key in request["decoder_enum_order"]}
        if request["output_schema"] != action_schema(enum_choices):
            raise ValueError(f"Sealed request {line_number} decoder schema does not match its recorded enum order.")
        rows.append(row)
    expected = summary.get("total_requests_prepared")
    if expected != 96 or len(rows) != expected:
        raise ValueError("Sable execution requires the complete 96-request / 48-pair bundle.")

    pairs = defaultdict(dict)
    for row in rows:
        key = (row.get("scenario"), row.get("repeat"))
        condition = row.get("condition")
        if condition not in CONDITIONS or condition in pairs[key]:
            raise ValueError("Bundle has duplicate or unknown matched conditions.")
        pairs[key][condition] = row
    if len(pairs) != 48:
        raise ValueError("Bundle does not contain exactly 48 matched pairs.")
    expected_pair_keys = {(scenario, repeat) for scenario in summary["scenarios"] for repeat in range(8)}
    if set(pairs) != expected_pair_keys:
        raise ValueError("Bundle does not contain eight exact paired seed blocks for each required state.")
    for scenario, metadata in summary["scenarios"].items():
        if metadata.get("paired_seeds") != 8 or metadata.get("requests_prepared") != 16:
            raise ValueError(f"Bundle public counts are inconsistent for state {scenario}.")
    changed_pairs = 0
    per_scenario_changed = Counter()
    for (scenario, repeat), pair in pairs.items():
        if set(pair) != CONDITIONS:
            raise ValueError(f"Matched pair {scenario}/{repeat} is incomplete.")
        base, candidate = pair["existing_order"], pair["neutral_order"]
        left, right = base["request"], candidate["request"]
        if base.get("model_seed") != candidate.get("model_seed"):
            raise ValueError("A matched pair has different model seeds.")
        for key in ("model", "system", "output_schema", "options", "decoder_enum_order"):
            if left[key] != right[key]:
                raise ValueError(f"Matched pair changes non-presentation field: {key}.")
        left_doc, right_doc = json.loads(left["observation"]), json.loads(right["observation"])
        if {key: value for key, value in left_doc.items() if key != "choices"} != {
                key: value for key, value in right_doc.items() if key != "choices"}:
            raise ValueError("Matched pair changes non-choice observation context.")
        if left_doc["choices"] != right_doc["choices"]:
            raise ValueError("Matched pair changes action text or legal choices.")
        if set(left_doc["choices"]) != set(right_doc["choices"]):
            raise ValueError("Matched pair changes the offered action set.")
        if left["observation_order"] != right["observation_order"]:
            changed_pairs += 1
            per_scenario_changed[scenario] += 1
    if changed_pairs != sum(int(item.get("order_changed_pairs", 0))
                            for item in summary["scenarios"].values()):
        raise ValueError("Recorded presentation-order change count is inconsistent with sealed requests.")
    if changed_pairs == 0:
        raise ValueError("Candidate condition did not change observation order in any pair.")
    return summary, rows


def validate_approved_bundle(bundle_dir):
    """Require the exact reviewed offline Sable preparation at the Test Lab seam."""
    summary, rows = validate_bundle(bundle_dir)
    root = Path(bundle_dir)
    summary_raw = (root / "public-summary.json").read_bytes()
    request_raw = (root / "private-matched-requests.jsonl").read_bytes()
    if (_sha(summary_raw) != APPROVED_SUMMARY_SHA256 or
            _sha(request_raw) != APPROVED_REQUESTS_SHA256 or
            summary.get("source_snapshot_sha256") != APPROVED_SOURCE_SNAPSHOT_SHA256):
        raise ValueError("The sealed Sable bundle does not match the reviewed offline preparation hashes.")
    return summary, rows


def _expected_chat(request):
    return {"model": request["model"],
            "messages": [{"role": "system", "content": request["system"]},
                         {"role": "user", "content": request["observation"]}],
            "stream": False, "think": False, "format": request["output_schema"],
            "keep_alive": "2m", "options": request["options"]}


def _interleaved_rows(rows):
    """Run paired conditions adjacent and rotate scenario order by seed block."""
    pair_map = {(row["scenario"], row["repeat"], row["condition"]): row for row in rows}
    scenarios = ["fresh", "reading", "workshop", "project", "companion", "many_actions"]
    repeats = sorted({row["repeat"] for row in rows})
    ordered = []
    for repeat in repeats:
        shift = repeat % len(scenarios)
        scenario_order = scenarios[shift:] + scenarios[:shift]
        for scenario in scenario_order:
            conditions = ["existing_order", "neutral_order"]
            if (repeat + scenarios.index(scenario)) % 2:
                conditions.reverse()
            ordered.extend(pair_map[(scenario, repeat, condition)] for condition in conditions)
    if len(ordered) != len(rows):
        raise ValueError("Sealed bundle could not be scheduled as complete matched pairs.")
    return ordered


def _action_category(prefix):
    if prefix == "read_unread":
        return "read_unread"
    if prefix == "next_page":
        return "next_page"
    if "read" in prefix or "page" in prefix or prefix in {"book_open", "book_continue"}:
        return "other_reading"
    if prefix.startswith(("craft", "make", "assemble")):
        return "crafting"
    if prefix.startswith(("move", "travel", "go_")):
        return "movement"
    if prefix.startswith(("inspect", "examine", "look")):
        return "inspection"
    if prefix.startswith(("reflect", "journal")):
        return "reflection"
    if prefix.startswith(("idle", "wait", "rest")):
        return "waiting"
    return "other"


ACTION_CATEGORIES = ("read_unread", "next_page", "other_reading", "crafting", "movement",
                    "inspection", "reflection", "waiting", "other", "invalid")


def _bootstrap_interval(values, seed, *, samples=5000):
    if not values:
        return None
    rng = random.Random(seed)
    means = []
    count = len(values)
    for _ in range(samples):
        means.append(sum(values[rng.randrange(count)] for _ in range(count)) / count)
    means.sort()
    return [means[int((samples - 1) * .025)], means[int((samples - 1) * .975)]]


def analyze_paired_outcomes(outcomes, bundle_sha256):
    """Return paired category risk differences, clustered by model seed."""
    pair_outcomes = defaultdict(dict)
    for item in outcomes:
        key = (item["scenario"], item["repeat"])
        pair_outcomes[key][item["condition"]] = item
    seed_values = defaultdict(lambda: defaultdict(list))
    state_values = defaultdict(lambda: defaultdict(list))
    complete_pairs = 0
    state_pair_counts = Counter()
    for (scenario, repeat), pair in pair_outcomes.items():
        if set(pair) != CONDITIONS:
            continue
        left, right = pair["existing_order"], pair["neutral_order"]
        if left.get("outcome") not in {"selected", "invalid"} or right.get("outcome") not in {"selected", "invalid"}:
            continue
        complete_pairs += 1
        state_pair_counts[scenario] += 1
        for category in ACTION_CATEGORIES:
            old = float(left.get("category") == category)
            new = float(right.get("category") == category)
            state_values[scenario][category].append(new - old)
            seed_values[repeat][category].append(new - old)

    effects = {"estimand": "paired risk difference: neutral minus existing, percentage points",
               "complete_pairs": complete_pairs,
               "seed_cluster_count": len(seed_values),
               "bootstrap": "5,000 percentile resamples of model-seed clusters; deterministic from bundle SHA-256",
               "overall": {}, "by_state": {}}
    seed_base = int(bundle_sha256[:16], 16)
    for category_index, category in enumerate(ACTION_CATEGORIES):
        clustered_means = [sum(seed_values[seed][category]) / len(seed_values[seed][category])
                           for seed in sorted(seed_values) if seed_values[seed][category]]
        overall_mean = sum(clustered_means) / len(clustered_means) if clustered_means else None
        overall_ci = _bootstrap_interval(clustered_means, seed_base + category_index) if clustered_means else None
        effects["overall"][category] = {
            "paired_seed_clusters": len(clustered_means),
            "risk_difference_percentage_points": round(overall_mean * 100, 3) if overall_mean is not None else None,
            "percentile_95_ci_percentage_points": [round(value * 100, 3) for value in overall_ci] if overall_ci else None,
        }
    for scenario_index, scenario in enumerate(("fresh", "reading", "workshop", "project", "companion", "many_actions")):
        effects["by_state"][scenario] = {"complete_pairs": state_pair_counts.get(scenario, 0), "categories": {}}
        for category_index, category in enumerate(ACTION_CATEGORIES):
            values = state_values[scenario][category]
            mean = sum(values) / len(values) if values else None
            interval = (_bootstrap_interval(values, seed_base + 100 + scenario_index * 100 + category_index)
                        if values else None)
            effects["by_state"][scenario]["categories"][category] = {
                "paired_seeds": len(values),
                "risk_difference_percentage_points": round(mean * 100, 3) if mean is not None else None,
                "percentile_95_ci_percentage_points": [round(value * 100, 3) for value in interval] if interval else None,
            }
    return effects


def execute_bundle(bundle_dir, output_dir, *, provider, guard, cutoff_epoch,
                   now=time.time, restore_margin=RESTORE_MARGIN_SECONDS,
                   request_timeout=180, permitted_output_root=None,
                   before_request=None, on_progress=None, require_approved=False):
    """Execute every sealed request once under a caller-owned guard.

    `provider` must expose `complete(...)` and `last_chat_payload`; `guard` must
    expose `check()`. The function neither launches a service nor issues a
    receipt. It checks the cutoff before each request and retains partial
    request/response evidence on any refusal or inference error.
    """
    if not callable(getattr(guard, "check", None)):
        raise ValueError("A live Test Lab worker guard is required.")
    if not callable(getattr(provider, "complete", None)):
        raise ValueError("An instrumented local inference provider is required.")
    summary, rows = (validate_approved_bundle(bundle_dir) if require_approved
                     else validate_bundle(bundle_dir))
    _reject_reparse_path(output_dir)
    output = Path(output_dir).resolve()
    if permitted_output_root is None:
        if "data/qualification" not in output.as_posix().lower():
            raise ValueError("Private output must be under data/qualification.")
    else:
        allowed = Path(permitted_output_root).resolve(strict=True)
        if output.parent != allowed or output.name != "sable-evidence":
            raise ValueError("Private execution evidence must be a direct Sable evidence child of this run.")
    output.mkdir(parents=True, exist_ok=True)
    _reject_reparse_path(output)
    trace_path = output / "private-execution.jsonl"
    if trace_path.exists():
        raise FileExistsError("Refusing to overwrite prior Sable execution evidence.")
    status = {"format": "sable-neutral-action-execution-v1", "state": "running",
              "bundle_requests": len(rows), "accepted": 0, "invalid_responses": 0,
              "inference_errors": 0, "actions": {}, "conditions": {},
              "source_snapshot_sha256": summary["source_snapshot_sha256"],
              "bundle_sha256": summary["private_requests_sha256"],
              "profile": summary["profile"], "started_utc": datetime.now(timezone.utc).isoformat()}
    outcomes = {condition: Counter() for condition in CONDITIONS}
    paired_outcomes = []
    failures = []
    started = time.perf_counter()
    try:
        with trace_path.open("x", encoding="utf-8") as trace:
            for ordinal, row in enumerate(_interleaved_rows(rows), 1):
                if before_request is not None:
                    before_request()
                guard.check()
                remaining = float(cutoff_epoch) - float(now()) - float(restore_margin)
                timeout = min(int(request_timeout), int(remaining) - 1)
                if timeout < 1:
                    raise TimeoutError("Restoration margin reached before next sealed request.")
                request = row["request"]
                attempt = {"ordinal": ordinal, "scenario": row["scenario"],
                           "repeat": row["repeat"], "model_seed": row["model_seed"],
                           "condition": row["condition"], "request_sha256": row["request_sha256"],
                           "request": request, "started_utc": datetime.now(timezone.utc).isoformat()}
                model_config = {"model": request["model"], "context": request["options"]["num_ctx"],
                                "tokens": request["options"]["num_predict"],
                                "temperature": request["options"]["temperature"],
                                "thinking": False, "timeout": timeout,
                                "seed": request["options"]["seed"]}
                started_request = time.perf_counter()
                try:
                    proposal, metrics = provider.complete(
                        request["system"], request["observation"], request["output_schema"], model_config)
                    actual_payload = getattr(provider, "last_chat_payload", None)
                    if actual_payload != _expected_chat(request):
                        raise RuntimeError("Actual /api/chat payload differs from the sealed request.")
                    choice = proposal.get("choice") if isinstance(proposal, dict) else None
                    valid = choice in json.loads(request["observation"])["choices"]
                    attempt.update({"response": proposal, "metrics": metrics, "valid": valid,
                                    "latency_ms": round((time.perf_counter() - started_request) * 1000, 1),
                                    "actual_chat_payload": actual_payload,
                                    "ended_utc": datetime.now(timezone.utc).isoformat()})
                    outcome = outcomes[row["condition"]]
                    if valid:
                        action = choice.partition(":")[0]
                        outcome[action] += 1
                        outcome["category:" + _action_category(action)] += 1
                        paired_outcomes.append({"scenario": row["scenario"], "repeat": row["repeat"],
                                                "condition": row["condition"], "outcome": "selected",
                                                "category": _action_category(action), "choice_prefix": action})
                        status["accepted"] += 1
                    else:
                        outcome["invalid"] += 1
                        paired_outcomes.append({"scenario": row["scenario"], "repeat": row["repeat"],
                                                "condition": row["condition"], "outcome": "invalid",
                                                "category": "invalid"})
                        status["invalid_responses"] += 1
                except BaseException as exc:
                    attempt.update({"error_type": type(exc).__name__, "error": str(exc),
                                    "latency_ms": round((time.perf_counter() - started_request) * 1000, 1),
                                    "ended_utc": datetime.now(timezone.utc).isoformat()})
                    status["inference_errors"] += 1
                    failures.append(attempt["error_type"] + ": " + attempt["error"])
                    paired_outcomes.append({"scenario": row["scenario"], "repeat": row["repeat"],
                                            "condition": row["condition"], "outcome": "error"})
                    trace.write(json.dumps(attempt, ensure_ascii=False, separators=(",", ":")) + "\n")
                    trace.flush()
                    raise
                encoded = json.dumps(attempt, ensure_ascii=False, separators=(",", ":")) + "\n"
                trace.write(encoded)
                trace.flush()
                if trace.tell() > MAX_OUTPUT_BYTES:
                    raise RuntimeError("Private Sable inference evidence exceeded the 64 MiB limit; last request was retained.")
                guard.check()
                if on_progress is not None:
                    on_progress(ordinal, len(rows), row, attempt)
    except BaseException as exc:
        status["state"] = "BLOCKED"
        status["error"] = f"{type(exc).__name__}: {exc}"
    else:
        status["state"] = "COMPLETE" if status["accepted"] + status["invalid_responses"] == len(rows) else "BLOCKED"
    status["wall_seconds"] = round(time.perf_counter() - started, 3)
    status["ended_utc"] = datetime.now(timezone.utc).isoformat()
    status["actions"] = {condition: {"choice_prefixes": dict(sorted(
        (key, value) for key, value in values.items() if not key.startswith("category:"))),
        "categories": dict(sorted((key.removeprefix("category:"), value)
                                   for key, value in values.items() if key.startswith("category:"))),
        "total_reading": sum(value for key, value in values.items()
                             if key.startswith("category:") and key.removeprefix("category:") in
                             {"read_unread", "next_page", "other_reading"}),
        "accepted": sum(value for key, value in values.items() if not key.startswith("category:")),
        "invalid": values.get("invalid", 0)} for condition, values in outcomes.items()}
    status["inference_errors_details"] = failures
    status["paired_category_effects"] = analyze_paired_outcomes(paired_outcomes, summary["private_requests_sha256"])
    status["private_trace_sha256"] = _sha(trace_path.read_bytes()) if trace_path.exists() else None
    (output / "public-summary.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
    return status
