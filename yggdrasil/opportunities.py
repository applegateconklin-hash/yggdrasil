"""Read-only, source-labelled opportunities derived from authoritative offers."""

import json
import hashlib
from collections import defaultdict

from .world import PLACES, VILLAGE


LOCAL_KINDS = {"inspect", "observe", "observe_wildlife", "collect", "make", "craft",
               "plant", "tend", "read_unread", "next_page", "browse", "search"}


def project(db, state, choices, scene, changes, previous_scene):
    """Describe a bounded sample of legal actions; never create an action offer."""
    if state["identity"] is None:
        return {"routes": [], "here": []}
    actor = state["identity"]["id"]
    discovered = {row[0] for row in db.execute(
        "SELECT place FROM discovered_places WHERE actor=?", (actor,))}
    recent = {}
    for row in db.execute(
        "SELECT id,kind,details FROM events WHERE origin='inhabitant' AND "
        "EXISTS (SELECT 1 FROM event_witnesses w WHERE w.event_id=events.id AND w.actor=?) "
        "ORDER BY id DESC LIMIT 128", (actor,)):
        details = json.loads(row["details"])
        choice = details.get("choice")
        if choice and choice not in recent:
            recent[choice] = (row["id"], row["kind"], details)

    routes = []
    grouped = defaultdict(list)
    for choice in choices:
        kind, _, target = choice.partition(":")
        if kind == "move" and target in PLACES:
            place = PLACES[target]
            card = {"action": choice, "place": place["name"], "basis": "known_route"}
            if target in VILLAGE or target in discovered:
                card["map_description"] = place["description"][:80]
            if choice in recent:
                card["last_committed_event"] = recent[choice][0]
            routes.append(card)
        elif kind in LOCAL_KINDS:
            grouped[kind].append(choice)

    # Include every offered local kind. Pick one stable representative per kind
    # without favoring the first catalog or object inserted into the offer map.
    def rank(value):
        return hashlib.sha256(f"{actor}:{state['place']}:{value}".encode()).digest()

    selected = []
    for kind, options in sorted(grouped.items()):
        # Small practical menus are complete so an arbitrary example cannot
        # make one recipe or plant more prominent than another.
        selected.extend(sorted(options) if kind in {"make", "plant"} else [min(options, key=rank)])
    direct_ids = {item["id"] for category in ("objects", "plants_and_landscape", "wildlife")
                  for item in scene["direct"][category]}
    same_place = previous_scene is not None and previous_scene["location"] == scene["location"]
    here = []
    for choice in selected:
        kind, _, target = choice.partition(":")
        card = {"action": choice, "basis": "directly_visible" if target in direct_ids else "available_here"}
        if choice in recent:
            event, outcome_kind, details = recent[choice]
            card["last_committed_event"] = event
            card["last_outcome_kind"] = outcome_kind
            if "new_passage" in details:
                card["new_passage_last_time"] = details["new_passage"]
            if "catalog_result" in details:
                card["catalog_changed_last_time"] = details["catalog_result"].get("changed")
        if same_place and target in direct_ids:
            card["target_changed_since_last_view"] = any(
                target in category[field] for category in changes.values()
                for field in ("now_visible", "changed"))
        here.append(card)
    return {"routes": routes, "here": here,
            "here_kind_counts": {kind: len(options) for kind, options in sorted(grouped.items())}}
