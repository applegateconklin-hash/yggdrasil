"""Deterministic full-request budgeting for an explicitly supplied tokenizer."""
from __future__ import annotations

import copy
import json


class ContextBudgetExceeded(ValueError):
    pass


def wire_text(payload):
    return json.dumps(payload, ensure_ascii=False)


def _required_continuity(observation):
    computer = observation.get("computer")
    if not isinstance(computer, dict):
        return None
    continuity = computer.get("project_continuity")
    if not isinstance(continuity, dict):
        return None
    project = continuity.get("active_project")
    if not isinstance(project, dict):
        return None
    return {"id": project.get("id"), "purpose": project.get("authored_purpose"),
            "revision": continuity.get("current_revision_id"),
            "last_edited_file": continuity.get("last_edited_file"),
            "saved_progress": copy.deepcopy(continuity.get("saved_progress"))}


def fit_request(payload, count_tokens, *, template_reserve=128):
    """Return an attributed copy of a request whose counted wire text fits.

    `count_tokens` must count the exact selected model tokenizer over the
    serialized payload. An absent or failing counter must not imply success.
    The reserve covers unmeasured chat-template framing; the integration owner
    must qualify its value for the selected model before live inference.
    """
    if not callable(count_tokens) or type(template_reserve) is not int or template_reserve < 0:
        raise ValueError("A tokenizer and nonnegative template reserve are required")
    request = copy.deepcopy(payload)
    try:
        context = request["options"]["num_ctx"]
        output = request["options"]["num_predict"]
        observation = json.loads(request["messages"][1]["content"])
        choices = observation["choices"]
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError("Request has no supported observation and context fields") from exc
    if (type(context) is not int or type(output) is not int or output < 1 or
            context <= output + template_reserve or not isinstance(choices, dict) or not choices):
        raise ValueError("Request context or legal choices are invalid")
    required = _required_continuity(observation)
    limit = context - output - template_reserve
    removed = []

    def check():
        request["messages"][1]["content"] = json.dumps(
            observation, ensure_ascii=False, separators=(",", ":"))
        count = count_tokens(wire_text(request))
        if type(count) is not int or count < 0:
            raise ValueError("Tokenizer returned an invalid count")
        return count

    count = check()
    if count <= limit:
        return request, {"wire_tokens": count, "limit": limit, "removed": removed}

    # Ordered removals are stable for identical request bytes. Authoritative
    # legal action keys, pending messages and active project facts are retained.
    candidates = []
    workspace = observation.get("cognitive")
    if isinstance(workspace, dict):
        for key in ("episodic_memory", "semantic_memory", "procedural", "observed_engagement",
                    "intention_steps", "curiosity", "learning", "working"):
            if key in workspace:
                candidates.append((f"cognitive.{key}", lambda key=key: workspace.pop(key, None)))
    for key in ("opportunities", "activity_summary"):
        if key in observation:
            candidates.append((key, lambda key=key: observation.pop(key, None)))
    for key in ("recent_events", "recent_outcomes", "recalled_memory"):
        items = observation.get(key)
        if isinstance(items, list):
            for _ in range(max(0, len(items) - 1)):
                candidates.append((key, lambda items=items: items.pop()))
    if isinstance(workspace, dict):
        candidates.append(("cognitive", lambda: observation.pop("cognitive", None)))
    computer = observation.get("computer")
    continuity = computer.get("project_continuity") if isinstance(computer, dict) else None
    if isinstance(continuity, dict):
        for key in ("recent_execution_results", "previous_revisions", "recent_projects"):
            items = continuity.get(key)
            if isinstance(items, list):
                for _ in range(max(0, len(items) - 1)):
                    candidates.append((f"computer.{key}", lambda items=items: items.pop(0)))
    candidates.append(("choice_descriptions", lambda: observation.__setitem__(
        "choices", {key: value[:52] if isinstance(value, str) else value
                    for key, value in observation["choices"].items()})))
    for name, change in candidates:
        change()
        removed.append(name)
        count = check()
        if count <= limit:
            if set(observation["choices"]) != set(choices) or _required_continuity(observation) != required:
                raise ContextBudgetExceeded("Required choices or project continuity changed")
            return request, {"wire_tokens": count, "limit": limit, "removed": removed}
    raise ContextBudgetExceeded(
        f"Request needs {count} tokenizer tokens but only {limit} are available")
