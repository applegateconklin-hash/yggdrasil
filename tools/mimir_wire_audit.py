"""Offline, synthetic-only comparison of explicitly attributed Ollama request envelopes.

Legacy provider-wire.jsonl has no arm or preflight attribution and is refused.
This helper reads sealed inputs; it makes no model or network request.
"""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from tools.mimir_accelerated import VirtualClock
from yggdrasil.actions import schema
from yggdrasil.knowledge import LocalArchive
from yggdrasil.migrations import CURRENT_VERSION, verify
from yggdrasil.simulation import SYSTEM, Simulation
from yggdrasil.store import Store


FORMAT = "yggdrasil-synthetic-wire-audit-v2"
MAX_MANIFEST = 32_768
MAX_FIXTURE = 512 * 1024 * 1024
MAX_WIRE = 16 * 1024 * 1024
MAX_ROWS = 400
MAX_ROOT_FILES = 32
MAX_ROOT_BYTES = 1024 * 1024 * 1024


class WireAuditError(ValueError):
    pass


class NoInference:
    def complete(self, *_args):
        raise AssertionError("Offline wire auditing cannot invoke inference.")

    def cancel(self):
        pass


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise WireAuditError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def parse_json(raw):
    try:
        return json.loads(raw, object_pairs_hook=unique_pairs,
                          parse_constant=lambda value: (_ for _ in ()).throw(WireAuditError(value)))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WireAuditError("Malformed UTF-8 JSON wire evidence.") from exc


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def same_typed_value(actual, expected):
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            same_typed_value(actual[key], value) for key, value in expected.items())
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(
            same_typed_value(left, right) for left, right in zip(actual, expected))
    return actual == expected


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def file_hash(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def sealed_file(root, relative, expected, limit):
    if (not isinstance(relative, str) or not relative or "\\" in relative or
            not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected)):
        raise WireAuditError("Sealed path or SHA-256 is invalid.")
    part = PurePosixPath(relative)
    if part.is_absolute() or any(item in {".", ".."} for item in part.parts):
        raise WireAuditError("Sealed path escapes its manifest directory.")
    current = root
    for item in part.parts:
        current = current / item
        if current.is_symlink():
            raise WireAuditError("Sealed input symlinks are refused.")
    path = current.resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size > limit:
        raise WireAuditError("Sealed input escapes its root or size budget.")
    if file_hash(path) != expected:
        raise WireAuditError("Sealed input SHA-256 mismatch.")
    return path


def inventory(root):
    entries = {}
    total = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise WireAuditError("Sealed input symlinks are refused.")
        key = path.relative_to(root).as_posix()
        if path.is_file():
            size = path.stat().st_size
            total += size
            if total > MAX_ROOT_BYTES:
                raise WireAuditError("Sealed directory exceeds its byte budget.")
            entries[key] = (size, file_hash(path))
        elif path.is_dir():
            entries[key] = None
        else:
            raise WireAuditError("Unexpected sealed input entry.")
        if len(entries) > MAX_ROOT_FILES:
            raise WireAuditError("Sealed input file budget exceeded.")
    return entries


def fixture_offers(path):
    for suffix in ("-wal", "-shm", "-journal"):
        if path.with_name(path.name + suffix).exists():
            raise WireAuditError("Fixture SQLite sidecars must be sealed before audit.")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        state = verify(db, expected=CURRENT_VERSION, full=True)
        if state["config"].get("qualification_synthetic") is not True or not state.get("identity"):
            raise WireAuditError("A marked synthetic resident fixture is required.")
        identity = state["identity"]
    with TemporaryDirectory() as directory:
        clone = Path(directory) / "fixture.sqlite3"
        shutil.copy2(path, clone)
        with closing(Store(clone, create=False)) as store:
            sim = Simulation(store, NoInference(), LocalArchive(), clock=VirtualClock(),
                             controlled=True, held=True)
            try:
                with store.transaction() as db:
                    config, _, observation, _, _, _ = sim.prepare_decision(db, sim.world(db))
            finally:
                sim.stop()
    # The observation encoder may shorten labels to meet its byte cap. Compare
    # exactly what the model sees, not the untrimmed internal offer dictionary.
    return identity, config, parse_json(observation)["choices"]


def rows(path):
    raw = path.read_bytes()
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise WireAuditError("Wire artifact is not UTF-8.") from exc
    if not 1 <= len(lines) <= MAX_ROWS or any(not line.strip() for line in lines):
        raise WireAuditError("Wire artifact is empty or exceeds its row budget.")
    values = [parse_json(line) for line in lines]
    if any(not isinstance(value, dict) for value in values):
        raise WireAuditError("Wire rows must be JSON objects.")
    return values


def check_request(payload, profile, first, expected_choices):
    if not isinstance(payload, dict) or set(payload) != {
            "model", "messages", "stream", "think", "format", "keep_alive", "options"}:
        raise WireAuditError("Constructed Ollama payload fields are missing or unexpected.")
    for field in ("model", "think", "options", "stream", "keep_alive"):
        if not same_typed_value(payload[field], profile[field]):
            raise WireAuditError(f"Static inference profile drifted: {field}.")
    messages = payload["messages"]
    if (not isinstance(messages, list) or len(messages) != 2 or
            [item.get("role") for item in messages if isinstance(item, dict)] != ["system", "user"] or
            any(not isinstance(item.get("content"), str) or set(item) != {"role", "content"}
                for item in messages if isinstance(item, dict))):
        raise WireAuditError("System/user message envelope drifted.")
    if sha(messages[0]["content"].encode("utf-8")) != profile["system_sha256"]:
        raise WireAuditError("System instruction fingerprint drifted.")
    observation = parse_json(messages[1]["content"])
    if not isinstance(observation, dict) or not isinstance(observation.get("identity"), dict):
        raise WireAuditError("Model-visible observation identity is missing.")
    identity = observation["identity"]
    if (identity.get("name") != profile["identity"]["name"] or
            identity.get("authored_self_description") != profile["identity"]["description"]):
        raise WireAuditError("Resident identity drifted from the fixture profile.")
    choices = observation.get("choices")
    if not isinstance(choices, dict) or not choices or any(
            not isinstance(key, str) or not isinstance(value, str) for key, value in choices.items()):
        raise WireAuditError("Model-visible legal choices are missing.")
    if not same_typed_value(payload["format"], schema(choices)):
        raise WireAuditError("Action schema differs from offered legal choices.")
    if first and choices != expected_choices:
        raise WireAuditError("First legal offer description or identity differs from the sealed fixture.")
    if first and sha(encoded(choices)) != profile["first_choice_map_sha256"]:
        raise WireAuditError("First legal offer map fingerprint drifted.")
    if first and sha(encoded(payload["format"])) != profile["first_schema_sha256"]:
        raise WireAuditError("First action schema fingerprint drifted.")


def audit(manifest_path):
    requested = Path(manifest_path)
    if requested.is_symlink():
        raise WireAuditError("Manifest symlinks are refused.")
    manifest_path = requested.resolve(strict=True)
    if manifest_path.stat().st_size > MAX_MANIFEST:
        raise WireAuditError("Manifest exceeds its size budget.")
    root = manifest_path.parent
    before = inventory(root)
    manifest = parse_json(manifest_path.read_bytes())
    if (not isinstance(manifest, dict) or manifest.get("format") != FORMAT or
            manifest.get("synthetic") is not True or not isinstance(manifest.get("fixture"), dict) or
            not isinstance(manifest.get("profile"), dict) or not isinstance(manifest.get("arms"), list) or
            len(manifest["arms"]) != 2):
        raise WireAuditError("Expected two explicitly attributed synthetic arms.")
    fixture = manifest["fixture"]
    source = sealed_file(root, fixture.get("database"), fixture.get("sha256"), MAX_FIXTURE)
    identity, config, initial_choices = fixture_offers(source)
    profile = manifest["profile"]
    required = {"model", "think", "options", "system_sha256", "first_choice_map_sha256",
                "first_schema_sha256",
                "identity", "stream", "keep_alive"}
    if (set(profile) != required or not isinstance(profile["options"], dict) or
            not {"num_ctx", "num_predict", "temperature"} <= set(profile["options"]) or
            not isinstance(profile["identity"], dict) or set(profile["identity"]) != {"name", "description"} or
            any(not isinstance(profile[key], str) or not re.fullmatch("[0-9a-f]{64}", profile[key])
                for key in ("system_sha256", "first_choice_map_sha256", "first_schema_sha256"))):
        raise WireAuditError("Frozen wire profile is incomplete.")
    options = profile["options"]
    base = {"num_ctx", "num_predict", "temperature"}
    cpu = {"num_gpu", "num_thread"}
    if profile["think"] is not False and profile["think"] != "low":
        raise WireAuditError("Think mode is unsupported by the current Ollama payload constructor.")
    if (set(options) not in (base, base | cpu) or
            type(options["num_ctx"]) is not int or type(options["num_predict"]) is not int or
            type(options["temperature"]) is not float or
            (set(options) == base | cpu and
             (type(options["num_gpu"]) is not int or options["num_gpu"] != 0 or
              type(options["num_thread"]) is not int or not 1 <= options["num_thread"] <= 64))):
        raise WireAuditError("Options are unsupported by the current Ollama payload constructor.")
    if (profile["identity"] != {"name": identity["name"], "description": identity["description"][:600]} or
            profile["model"] != config["model"] or
            profile["options"]["num_ctx"] != config["context"] or
            profile["options"]["num_predict"] != config["tokens"] or
            profile["options"]["temperature"] != 0.65 or
            profile["stream"] is not False or
            profile["keep_alive"] != ("15s" if config.get("quiet") else "2m") or
            sha(SYSTEM.encode("utf-8")) != profile["system_sha256"] or
            sha(encoded(initial_choices)) != profile["first_choice_map_sha256"] or
            sha(encoded(schema(initial_choices))) != profile["first_schema_sha256"]):
        raise WireAuditError("Frozen profile differs from the sealed fixture.")
    files = [manifest_path, source]
    summary = []
    for arm in manifest["arms"]:
        if not isinstance(arm, dict) or set(arm) != {"arm", "wire", "sha256", "fixture_sha256"}:
            raise WireAuditError("Arm attribution is missing or ambiguous.")
        name = arm["arm"]
        if isinstance(name, str) and name.casefold() == "preflight":
            raise WireAuditError("Preflight identity is reserved and cannot name a decision arm.")
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name) or
                arm["fixture_sha256"] != fixture["sha256"]):
            raise WireAuditError("Arm fixture attribution differs.")
        path = sealed_file(root, arm["wire"], arm["sha256"], MAX_WIRE)
        if any(path.samefile(existing) for existing in files):
            raise WireAuditError("Sealed inputs must be distinct physical files.")
        files.append(path)
        for ordinal, row in enumerate(rows(path), start=1):
            if (set(row) != {"arm", "ordinal", "phase", "fixture_sha256", "input"} or
                    row["arm"] != name or type(row["ordinal"]) is not int or row["ordinal"] != ordinal or
                    row["phase"] != "decision" or row["fixture_sha256"] != fixture["sha256"]):
                raise WireAuditError("Missing, duplicate, reordered or preflight wire attribution.")
            check_request(row["input"], profile, ordinal == 1, initial_choices)
        summary.append({"arm": name, "requests": ordinal})
    if summary[0]["arm"] == summary[1]["arm"]:
        raise WireAuditError("Two distinct arm identities are required.")
    preflight_count = 0
    if "preflight" in manifest:
        pre = manifest["preflight"]
        if not isinstance(pre, dict) or set(pre) != {"wire", "sha256"}:
            raise WireAuditError("Preflight must be an explicit separate artifact.")
        path = sealed_file(root, pre["wire"], pre["sha256"], MAX_WIRE)
        if any(path.samefile(existing) for existing in files):
            raise WireAuditError("Preflight aliases an arm or fixture input.")
        files.append(path)
        for ordinal, row in enumerate(rows(path), start=1):
            if (set(row) != {"arm", "ordinal", "phase", "input"} or row["arm"] != "preflight" or
                    row["phase"] != "preflight" or type(row["ordinal"]) is not int or
                    row["ordinal"] != ordinal or not isinstance(row["input"], dict)):
                raise WireAuditError("Preflight rows must be separately attributed.")
            preflight_count = ordinal
    if inventory(root) != before:
        raise WireAuditError("Sealed wire evidence changed during audit.")
    return {"arms": summary, "preflight_excluded": preflight_count,
            "fixture_sha256": fixture["sha256"], "profile_sha256": sha(encoded(profile))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    print(json.dumps(audit(parser.parse_args().manifest), sort_keys=True))


if __name__ == "__main__":
    main()
