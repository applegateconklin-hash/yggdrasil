"""HTTP-neutral owner interface for ResidentComputingHTTPV1."""
from __future__ import annotations

import uuid

from .migrations import valid_world_id


CONTRACT = "ResidentComputingHTTPV1"
OWNER_OPERATIONS = frozenset({"publish", "games", "start", "run", "input", "output",
                              "status", "save", "resume", "end"})


def _request_id(prefix):
    return prefix + "-" + uuid.uuid4().hex


def _call(sim, operation, arguments, *, owner_id=None):
    request_id = _request_id("owner-http")
    if hasattr(sim, "computer") and sim.computer is not None:
        if owner_id is not None:
            result = sim.computer.owner_action(owner_id, operation, arguments, request_id)
        else:
            result = sim.computer.dispatch(operation, arguments, request_id)
    elif owner_id is not None and hasattr(sim, "owner_computer_action"):
        result = sim.owner_computer_action(owner_id, operation, arguments, request_id)
    elif hasattr(sim, "computer_action"):
        result = sim.computer_action(operation, arguments, request_id)
    else:
        raise ValueError("World runtime has no resident computer interface")
    if isinstance(result, dict) and "ok" in result:
        if not result["ok"]:
            raise ValueError(result.get("error", {}).get("message", "Computer operation failed"))
        return result.get("result", {})
    return result


def active_worlds(server, owner_id):
    targets = []
    seen = set()
    if server.sim is not None and server.sim.computer is not None:
        try:
            info = _call(server.sim, "summary", {}, owner_id=owner_id)
            targets.append({**info, "runtime_state": "running"})
            seen.add(info["world_id"])
        except (OSError, RuntimeError, ValueError):
            pass
    if server.world_workers is not None:
        for record in server.world_workers.list():
            world_id = record.get("world")
            if world_id in seen or record.get("state") in {"stopped", "failure", "unknown", "stopping"}:
                continue
            worker = server.world_workers.simulation(world_id)
            if worker is None:
                continue
            try:
                info = _call(worker, "summary", {}, owner_id=owner_id)
                if not info.get("world_id"):
                    continue
                targets.append({**info, "runtime_state": record["state"]})
                seen.add(world_id)
            except (OSError, RuntimeError, ValueError, AttributeError):
                continue
    return {"contract": CONTRACT, "contract_version": 1, "worlds": targets}


def target_for(server, world_id, owner_id):
    if not isinstance(world_id, str) or not valid_world_id(world_id):
        raise ValueError("Choose a registered world identity")
    if server.sim is not None and server.sim.store.world_id == world_id and server.sim.computer is not None:
        return server.sim
    workers = server.world_workers
    if workers is not None and workers.simulation(world_id) is not None:
        target = workers.simulation(world_id)
        status = _call(target, "summary", {}, owner_id=owner_id)
        if status.get("world_id") == world_id:
            return target
    raise ValueError("The selected Ginnungagap computer is not running")


def inspect_projects(server, world_id, owner_id):
    sim = target_for(server, world_id, owner_id)
    result = _call(sim, "inspect-projects", {}, owner_id=owner_id)
    return {"contract": CONTRACT, "contract_version": 1, "world_id": world_id,
            "resident_id": (sim.computer.resident_id if getattr(sim, "computer", None)
                             else sim.resident_id), "projects": result.get("projects", [])[:64]}


def inspect_project(server, world_id, project_id, owner_id):
    if not isinstance(project_id, str) or len(project_id) > 80:
        raise ValueError("Project identity is invalid")
    sim = target_for(server, world_id, owner_id)
    result = _call(sim, "inspect-project", {"project_id": project_id}, owner_id=owner_id)
    return {"contract": CONTRACT, "contract_version": 1, "world_id": world_id,
            "project": result}


def read_source(server, world_id, project_id, path, owner_id, start_line=1, end_line=40):
    if (not isinstance(project_id, str) or len(project_id) > 80 or not isinstance(path, str)
            or len(path) > 240 or type(start_line) is not int or type(end_line) is not int
            or start_line < 1 or end_line < start_line or end_line - start_line > 99):
        raise ValueError("Source excerpt request is outside its bound")
    sim = target_for(server, world_id, owner_id)
    result = _call(sim, "read-source", {"project_id": project_id, "path": path,
                                        "start_line": start_line, "end_line": end_line}, owner_id=owner_id)
    return {"contract": CONTRACT, "contract_version": 1, "world_id": world_id,
            "project_id": project_id, "excerpt": result}


def owner_action(server, world_id, owner_id, operation, arguments):
    if operation not in OWNER_OPERATIONS:
        raise ValueError("Choose a supported owner-computing operation")
    if not isinstance(arguments, dict) or len(arguments) > 12:
        raise ValueError("Owner-computing arguments are invalid")
    sim = target_for(server, world_id, owner_id)
    result = _call(sim, operation, arguments, owner_id=owner_id)
    return {"contract": CONTRACT, "contract_version": 1, "world_id": world_id, "result": result}
