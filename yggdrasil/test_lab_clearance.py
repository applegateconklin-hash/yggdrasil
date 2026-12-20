"""Single-run owner-attested GPU clearance and fail-closed local resource checks."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import secrets
import subprocess
import time

import psutil

from .inference import InferenceError, Ollama


ACKS = ("calendar_checked", "projects_released", "owner_activity_clear")
DAYTIME_OVERRIDE = "after_hours_override"
MAX_WINDOW = timedelta(hours=8)
RESTORE_MARGIN = timedelta(seconds=120)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def config_hash(config):
    return hashlib.sha256(canonical(config)).hexdigest()


def key_at(root, *, create=False):
    path = Path(root) / "clearance.key"
    if create and not path.exists():
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(descriptor, "wb") as target:
                target.write(secrets.token_bytes(32))
    try:
        info = path.lstat()
        if (path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & 0x400) or
                path.resolve(strict=True).parent != Path(root).resolve(strict=True)):
            raise ValueError("The private Test Lab clearance key is redirected outside its configured root.")
        key = path.read_bytes()
    except OSError as exc:
        raise ValueError(f"The private Test Lab clearance key is missing or unreadable at {path}; "
                         "restore the configured Test Lab data root and key permissions before retrying.") from exc
    if len(key) != 32:
        raise ValueError("The private Test Lab clearance key is invalid.")
    return key


def utc_value(value):
    if not isinstance(value, str):
        raise ValueError("Supply an ISO 8601 UTC window end.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Supply an ISO 8601 UTC window end.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError("The clearance window must be UTC.")
    return parsed.astimezone(timezone.utc)


def after_hours_window(start_utc, end_utc):
    """Whether the complete owner window falls in the standard 18:00–08:00 period."""
    start, end = start_utc.astimezone(), end_utc.astimezone()
    starts_after_hours = start.hour >= 18 or start.hour < 8
    ends_after_hours = (end.hour >= 18 or end.hour < 8 or
                        (end.hour == 8 and end.minute == 0 and end.second == 0 and end.microsecond == 0))
    return starts_after_hours and ends_after_hours


def validate_owner_window(end_utc, acknowledgments, *, now=None):
    """Pure validation shared by the readiness preview and receipt issuance."""
    now = now or datetime.now(timezone.utc)
    end = utc_value(end_utc)
    if (not isinstance(acknowledgments, dict) or
            set(acknowledgments) not in (set(ACKS), set(ACKS) | {DAYTIME_OVERRIDE}) or
            any(acknowledgments[key] is not True for key in ACKS) or
            (DAYTIME_OVERRIDE in acknowledgments and
             type(acknowledgments[DAYTIME_OVERRIDE]) is not bool)):
        raise ValueError("Confirm calendars, competing-project release and owner activity.")
    if not timedelta(minutes=15) <= end - now <= MAX_WINDOW:
        raise ValueError("Choose a current GPU window between 15 minutes and eight hours.")
    override = acknowledgments.get(DAYTIME_OVERRIDE, False)
    if not override and not after_hours_window(now, end):
        raise ValueError("This window is outside 18:00–08:00 local host time. Check the owner-authorized daytime override.")
    return end


def make_receipt(root, *, config, config_id, request_id, run_id, end_utc, acknowledgments,
                 now=None):
    now = now or datetime.now(timezone.utc)
    end = validate_owner_window(end_utc, acknowledgments, now=now)
    override = acknowledgments.get(DAYTIME_OVERRIDE, False)
    body = {"id": secrets.token_hex(16), "run_id": run_id, "config_id": config_id,
            "request_id": request_id, "config_sha256": config_hash(config), "device": "gpu",
            "issued_utc": now.isoformat(), "start_utc": now.isoformat(),
            "end_utc": end.isoformat(),
            "expires_utc": min(now + timedelta(minutes=5), end - RESTORE_MARGIN).isoformat(),
            "attestations": {**{key: True for key in ACKS}, DAYTIME_OVERRIDE: override},
            "calendar_source": "owner_attested"}
    body["signature"] = hmac.new(key_at(root), canonical(body), hashlib.sha256).hexdigest()
    return body


def verify_receipt(root, receipt, *, config, run_id, request_id=None, now=None):
    now = now or datetime.now(timezone.utc)
    if not isinstance(receipt, dict):
        raise ValueError("GPU clearance receipt is missing.")
    body = {key: value for key, value in receipt.items() if key != "signature"}
    expected = hmac.new(key_at(root), canonical(body), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(str(receipt.get("signature", "")), expected):
        raise ValueError("GPU clearance receipt signature is invalid.")
    if (body.get("device") != "gpu" or body.get("run_id") != run_id
            or body.get("config_sha256") != config_hash(config)
            or (request_id is not None and body.get("request_id") != request_id)):
        raise ValueError("GPU clearance does not match this run and exact configuration.")
    attestations = body.get("attestations")
    if not isinstance(attestations, dict) or set(attestations) not in (
            set(ACKS), set(ACKS) | {DAYTIME_OVERRIDE}):
        raise ValueError("GPU clearance attestations are incomplete.")
    if any(attestations.get(key) is not True for key in ACKS):
        raise ValueError("GPU clearance attestations are incomplete.")
    override = attestations.get(DAYTIME_OVERRIDE, False)
    if type(override) is not bool:
        raise ValueError("GPU daytime override must be an explicit Boolean value.")
    if not override and not after_hours_window(utc_value(body.get("issued_utc")),
                                               utc_value(body.get("end_utc"))):
        raise ValueError("This GPU receipt does not authorize a daytime window.")
    if (now < utc_value(body.get("start_utc")) or now > utc_value(body.get("expires_utc"))
            or now >= utc_value(body.get("end_utc")) - RESTORE_MARGIN):
        raise ValueError("GPU clearance has expired or the restoration margin is unavailable.")
    return body


def make_local_start_receipt(root, *, config, config_id, request_id, run_id, now=None):
    """Sign one local-admin Start; does not create or replace the private key."""
    now = now or datetime.now(timezone.utc)
    body = {"id": secrets.token_hex(16), "run_id": run_id, "config_id": config_id,
            "request_id": request_id, "config_sha256": config_hash(config),
            "device": "gpu", "issued_utc": now.isoformat(),
            "expires_utc": (now + timedelta(minutes=5)).isoformat(),
            "authorization": "local_authenticated_admin_start"}
    body["signature"] = hmac.new(key_at(root), canonical(body), hashlib.sha256).hexdigest()
    return body


def verify_local_start_receipt(root, receipt, *, config, config_id, run_id, request_id, now=None):
    """Validate a single-use receipt independently in the GPU worker."""
    now = now or datetime.now(timezone.utc)
    if not isinstance(receipt, dict):
        raise ValueError("Single-use local GPU owner receipt is missing.")
    body = {key: value for key, value in receipt.items() if key != "signature"}
    expected = hmac.new(key_at(root), canonical(body), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(str(receipt.get("signature", "")), expected):
        raise ValueError("Single-use local GPU owner receipt signature is invalid.")
    if (body.get("authorization") != "local_authenticated_admin_start" or
            body.get("device") != "gpu" or body.get("config_id") != config_id or
            body.get("run_id") != run_id or body.get("request_id") != request_id or
            body.get("config_sha256") != config_hash(config)):
        raise ValueError("Single-use local GPU owner receipt does not match this exact run and configuration.")
    issued = datetime.fromisoformat(str(body.get("issued_utc", "")).replace("Z", "+00:00"))
    expires = datetime.fromisoformat(str(body.get("expires_utc", "")).replace("Z", "+00:00"))
    if issued.tzinfo is None or expires.tzinfo is None or not issued <= now <= expires:
        raise ValueError("Single-use local GPU owner receipt is expired or invalid.")
    return body


COMPUTE_NAMES = ("ollama", "llama", "python", "pytorch", "tensorflow", "cuda", "stable-diffusion", "comfyui")
MIN_FREE_VRAM_MIB = 18 * 1024


def gpu_snapshot(*, owned_pid=None, baseline_pids=None, baseline_names=None,
                 baseline_created=None, diagnostics=None):
    """Probe the GPU, allowing only owner-attested, low-activity WDDM desktop clients.

    Windows lists ordinary graphics clients in query-compute-apps. A new PID after
    the worker's baseline is still a conflict, including one with an unreadable name.
    """
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    def query(*args):
        try:
            return subprocess.run(["nvidia-smi", *args], capture_output=True, text=True,
                                  check=True, timeout=4, creationflags=flags).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError("NVIDIA GPU telemetry is unavailable; check the driver and competing workloads.") from exc
    stats = query("--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits").splitlines()
    if len(stats) != 1:
        raise RuntimeError("Exactly one NVIDIA GPU must be available for Test Lab.")
    try:
        utilization, used, total = (int(part.strip()) for part in stats[0].split(","))
    except ValueError as exc:
        raise RuntimeError("NVIDIA GPU telemetry was incomplete.") from exc
    lines = query("--query-compute-apps=pid,process_name", "--format=csv,noheader,nounits").splitlines()
    compute = {}
    for line in lines:
        if not line.strip() or "No running processes" in line:
            continue
        parts = line.split(",", 1)
        if len(parts) != 2 or not parts[0].strip().isdigit() or not parts[1].strip():
            raise RuntimeError("NVIDIA compute process telemetry could not be parsed.")
        pid, name = int(parts[0].strip()), parts[1].strip()
        if name.lower() in {"[insufficient permissions]", "[unknown]", "n/a"}:
            try:
                name = psutil.Process(pid).name()
            except psutil.Error as exc:
                raise RuntimeError("A GPU process identity could not be verified.") from exc
        if not name or name.startswith("["):
            raise RuntimeError("A GPU process identity could not be verified.")
        compute[pid] = name
    if diagnostics is not None:
        diagnostics.update(gpu_percent=utilization, vram_used_mib=used,
                           vram_free_mib=total - used, vram_total_mib=total,
                           compute_pids=sorted(compute),
                           compute_names={str(pid): name for pid, name in sorted(compute.items())})
    owned = {owned_pid} if owned_pid else set()
    if owned_pid:
        try:
            owned.update(child.pid for child in psutil.Process(owned_pid).children(recursive=True))
        except psutil.Error as exc:
            raise RuntimeError("The owned GPU worker process cannot be verified.") from exc
    for pid, name in compute.items():
        if pid not in owned and any(term in Path(name).name.lower() for term in COMPUTE_NAMES):
            raise RuntimeError(f"A competing GPU compute process is active: PID {pid} ({name}); "
                               f"GPU {utilization}%, VRAM free {total - used}/{total} MiB.")
    created = {}
    for pid in compute:
        try:
            stamp = psutil.Process(pid).create_time()
        except psutil.Error as exc:
            raise RuntimeError("A GPU process creation identity could not be verified.") from exc
        if not isinstance(stamp, (int, float)) or not math.isfinite(stamp) or stamp <= 0:
            raise RuntimeError("A GPU process creation identity could not be verified.")
        created[str(pid)] = stamp
    if baseline_pids is not None and compute.keys() - set(baseline_pids) - owned:
        raise RuntimeError("A new non-owned GPU process appeared during the experiment.")
    if baseline_names is not None:
        for pid, name in compute.items():
            if pid not in owned and str(pid) in baseline_names and (
                    Path(name).name.casefold() != Path(baseline_names[str(pid)]).name.casefold()):
                raise RuntimeError("A baseline GPU process identity changed during the experiment.")
    if baseline_created is not None:
        for pid, stamp in created.items():
            if int(pid) not in owned and pid in baseline_created and stamp != baseline_created[pid]:
                raise RuntimeError("A baseline GPU process was replaced during the experiment.")
    if owned_pid is None and (total - used < MIN_FREE_VRAM_MIB or utilization > 25):
        raise RuntimeError(f"GPU preflight refused: GPU utilization {utilization}% (limit 25%), "
                           f"free VRAM {total - used}/{total} MiB (minimum {MIN_FREE_VRAM_MIB} MiB); "
                           f"compute processes {compute}.")
    if owned_pid is not None and total - used < 600:
        raise RuntimeError(f"GPU runtime stopped: free VRAM {total - used}/{total} MiB "
                           f"(minimum 600 MiB), GPU utilization {utilization}%, processes {compute}.")
    try:
        response = Ollama().request("/api/ps", timeout=3)
        if not isinstance(response, dict) or not isinstance(response.get("models"), list):
            raise RuntimeError("Primary Ollama residency response is malformed.")
        primary = response["models"]
    except InferenceError as exc:
        # An absent primary service is safe. A reachable but broken or timed-out
        # service cannot prove that it has no resident model in GPU memory.
        if not isinstance(exc.__cause__, ConnectionRefusedError):
            raise RuntimeError("Primary Ollama residency could not be verified.") from exc
        primary = []
    if diagnostics is not None:
        diagnostics["primary_models"] = len(primary)
    if primary:
        raise RuntimeError("The primary Ollama service has an active model.")
    return {"gpu_percent": utilization, "vram_used_mib": used,
            "vram_free_mib": total - used,
            "vram_total_mib": total, "compute_pids": sorted(compute),
            "compute_names": {str(pid): name for pid, name in sorted(compute.items())},
            "compute_created": created,
            "owned_pids": sorted(owned), "primary_models": len(primary)}


def stable_gpu_baseline(*, samples=3, interval=1, diagnostics=None):
    """Require a short sustained quiet interval before an owned inference service starts."""
    observed = []
    for index in range(samples):
        if index:
            time.sleep(interval)
        sample_details = {}
        try:
            observed.append(gpu_snapshot(diagnostics=sample_details) if diagnostics is not None else gpu_snapshot())
        finally:
            if diagnostics is not None:
                diagnostics.setdefault("samples", []).append(sample_details)
    latest = dict(observed[-1])
    latest["compute_pids"] = sorted(set().union(*(sample["compute_pids"] for sample in observed)))
    names = {}
    created = {}
    for sample in observed:
        for pid, name in sample["compute_names"].items():
            if pid in names and Path(names[pid]).name.casefold() != Path(name).name.casefold():
                raise RuntimeError("A GPU process identity changed during the quiet baseline.")
            names[pid] = name
        for pid, stamp in sample["compute_created"].items():
            if pid in created and created[pid] != stamp:
                raise RuntimeError("A GPU process was replaced during the quiet baseline.")
            created[pid] = stamp
    latest["compute_names"] = names
    latest["compute_created"] = created
    latest["quiet_samples"] = [{"gpu_percent": sample["gpu_percent"],
                                "vram_free_mib": sample["vram_free_mib"],
                                "compute_pids": sample["compute_pids"]} for sample in observed]
    return latest
