"""Versioned world definitions and owner configuration policy."""

from __future__ import annotations

from dataclasses import dataclass
import json

from . import world
from .ginnungagap import layout as ginnungagap_layout


WORLD_DEFINITION_VERSION = 1
WORLD_TYPES = {
    "MIDGARD": {"presets": ("DEFAULT",), "default_preset": "DEFAULT"},
    "GINNUNGAGAP": {"presets": ("VOID", "FRONTIER"), "default_preset": "VOID"},
}
RESOURCE_DEFAULTS = {
    "wasm_memory_bytes": 134217728, "host_process_bytes": 536870912,
    "fuel": 10000000000, "active_seconds": 120, "idle_seconds": 3600,
    "session_seconds": 3600, "storage_bytes": 2097152, "file_bytes": 262144,
    "file_count": 64, "output_bytes": 16384, "console_bytes": 65536,
    "concurrent_programs": 2,
}


class WorldDefinitionError(ValueError):
    pass


def normalize_configuration(value=None, *, world_type="MIDGARD", preset=None, seed=0):
    """Validate a complete persisted V1 world definition without granting execution."""
    if not isinstance(world_type, str):
        raise WorldDefinitionError("Choose a supported world type.")
    world_type = world_type.upper()
    descriptor = WORLD_TYPES.get(world_type)
    if descriptor is None:
        raise WorldDefinitionError("Choose MIDGARD or GINNUNGAGAP.")
    preset = (preset or descriptor["default_preset"]).upper() if isinstance(preset or descriptor["default_preset"], str) else None
    if preset not in descriptor["presets"]:
        raise WorldDefinitionError("The preset is not available for this world type.")
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise WorldDefinitionError("World seed must be from 0 through 4,294,967,295.")
    if value is None:
        value = {}
    if not isinstance(value, dict) or value.get("version", 1) != 1:
        raise WorldDefinitionError("Unsupported world configuration version.")
    allowed = {"version", "laboratory_mode", "computing_enabled", "programming_enabled",
               "documentation_access", "general_library_access", "correspondence_policy",
               "welcome_letter_enabled", "journal_policy", "resource_limits", "creative_permissions"}
    if value.keys() - allowed:
        raise WorldDefinitionError("World configuration contains unsupported fields.")
    base = {
        "version": 1, "laboratory_mode": False, "computing_enabled": False,
        "programming_enabled": world_type == "GINNUNGAGAP", "documentation_access": True,
        "general_library_access": True, "correspondence_policy": "home_terminal",
        "welcome_letter_enabled": True,
        "journal_policy": {"version": 1, "limit_per_hour": 10},
        "resource_limits": dict(RESOURCE_DEFAULTS),
        "creative_permissions": {"projects": world_type == "GINNUNGAGAP",
                                  "programs": world_type == "GINNUNGAGAP", "world_mutation": False},
    }
    if value.get("version", 1) != 1:
        raise WorldDefinitionError("Unsupported world configuration version.")
    for key in allowed - {"version"}:
        if key in value:
            base[key] = value[key]
    for key in ("laboratory_mode", "computing_enabled", "programming_enabled", "documentation_access",
                "general_library_access", "welcome_letter_enabled"):
        if type(base[key]) is not bool:
            raise WorldDefinitionError(f"{key} must be true or false.")
    if base["computing_enabled"] and not base["laboratory_mode"]:
        raise WorldDefinitionError("Resident execution can only be enabled in an explicit disposable laboratory world.")
    if base["correspondence_policy"] not in {"disabled", "home_terminal", "portable"}:
        raise WorldDefinitionError("Choose a supported correspondence policy.")
    journal = base["journal_policy"]
    if (not isinstance(journal, dict) or set(journal) != {"version", "limit_per_hour"}
            or journal["version"] != 1 or (journal["limit_per_hour"] is not None and
            (type(journal["limit_per_hour"]) is not int or not 0 <= journal["limit_per_hour"] <= 1000))):
        raise WorldDefinitionError("Journal policy must be version 1 with a limit from 0 to 1,000 or null.")
    limits = base["resource_limits"]
    if not isinstance(limits, dict) or set(limits) != set(RESOURCE_DEFAULTS):
        raise WorldDefinitionError("Resource limits must include the complete supported V1 set.")
    for key, default in RESOURCE_DEFAULTS.items():
        maximum = default if key in {"wasm_memory_bytes", "host_process_bytes", "fuel", "active_seconds",
                                     "idle_seconds", "session_seconds", "storage_bytes", "file_bytes",
                                     "file_count", "output_bytes", "console_bytes", "concurrent_programs"} else None
        if type(limits[key]) is not int or limits[key] <= 0 or limits[key] > maximum:
            raise WorldDefinitionError(f"Unsupported resource limit: {key}.")
    permissions = base["creative_permissions"]
    if (not isinstance(permissions, dict) or set(permissions) != {"projects", "programs", "world_mutation"}
            or any(type(enabled) is not bool for enabled in permissions.values())):
        raise WorldDefinitionError("Creative permissions must be explicit booleans.")
    if permissions["world_mutation"]:
        raise WorldDefinitionError("World mutation is unavailable until an independently validated world broker exists.")
    if base["programming_enabled"] != permissions["programs"]:
        raise WorldDefinitionError("Programming permission and programming capability must agree.")
    return {"version": 1, "world_type": world_type, "environment_preset": preset,
            "world_seed": seed, **base}


@dataclass(frozen=True)
class WorldDefinitionV1:
    world_type: str
    environment_preset: str
    seed: int
    places: dict
    objects: dict
    paths: tuple
    connections: dict
    capabilities: dict
    environment: dict
    configuration: dict

    def presentation(self):
        return {"version": 1, "type": self.world_type, "preset": self.environment_preset,
                "seed": self.seed, "places": self.places, "paths": list(self.paths),
                "objects": self.objects, "capabilities": self.capabilities,
                "environment": self.environment}


def from_configuration(configuration):
    metadata = {"world_type", "environment_preset", "world_seed"}
    settings = {key: value for key, value in configuration.items() if key not in metadata}
    config = normalize_configuration(settings, world_type=configuration.get("world_type", "MIDGARD"),
                                     preset=configuration.get("environment_preset"),
                                     seed=configuration.get("world_seed", 0))
    world_type, preset, seed = config["world_type"], config["environment_preset"], config["world_seed"]
    if world_type == "MIDGARD":
        places, objects, paths, connections = world.PLACES, world.OBJECTS, tuple(tuple(path) for path in world.PATHS), world.APPROACHES
        environment = {"kind": "qualified-midgard", "version": 1, "seed": seed}
    else:
        places, objects, paths, connections, environment = ginnungagap_layout(preset, seed)
    capabilities = {
        "autonomy": True, "reading": config["general_library_access"],
        "documentation": config["documentation_access"],
        "correspondence": config["correspondence_policy"] != "disabled",
        "computer": world_type == "GINNUNGAGAP", "programming": config["programming_enabled"],
        "python_execution": bool(config["computing_enabled"] and config["laboratory_mode"]),
        "world_mutation": False,
    }
    return WorldDefinitionV1(world_type, preset, seed, places, objects, tuple(paths), connections,
                             capabilities, environment, config)


def encode(configuration):
    return json.dumps(configuration, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
