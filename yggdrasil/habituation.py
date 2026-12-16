"""Bounded, resident-local evidence of repeated experiences and voluntary engagement."""

from hashlib import blake2s
import json
import math

from .memory import terms
from .mimir import LOCAL_READS
from .world import PLACES

HALF_LIVES = (120, 900, 7200)
EXPOSURE_LIMIT = 64
THEME_LIMIT = 12
SCENE_LIMIT = 16
ENGAGEMENT_LIMIT = 12
STATE = "habituation_by_resident"
ENABLED = "habituation"
PRACTICAL = {"collect", "make", "craft", "plant", "tend", "place_piece"}
OBSERVATIONS = {"inspect", "observe", "observe_wildlife", "forecast"}
WRITING = {"draft", "write", "revise", "finish_draft", "reading_note"}
ARCHIVE_READS = {"ia_open", "ia_unread", "ia_next", "ia_previous", "ia_resume_mark", "ia_read"}


def fingerprint(value):
    return blake2s(json.dumps(value, sort_keys=True, separators=(",", ":")).encode(), digest_size=8).hexdigest()


def scene_stamp(direct, sky, stock, objects):
    """Ignore exact coordinates, clock changes, temperatures, and rendering updates."""
    signature = {
        "terrain": direct["terrain"],
        "objects": sorted(item["id"] for item in direct["objects"]),
        "plants": sorted((item["id"], item["kind"]) for item in direct["plants_and_landscape"]),
        "wildlife": sorted((item["id"], item["species"], item["activity"]) for item in direct["wildlife"]),
        "people": sorted(item["id"] for item in direct["people"]),
        "stock": stock,
        "made": sorted((item["id"], item["kind"]) for item in objects),
    }
    if direct["terrain"] != "indoors":
        signature["weather"] = sky.get("label")
        signature["daylight"] = sky.get("daylight")
    return fingerprint(signature)


def pressure(entry, tick):
    if entry is None:
        return (0.0, 0.0, 0.0)
    elapsed = max(0, tick - entry["tick"])
    return tuple(value * math.exp2(-elapsed / horizon) for value, horizon in zip(entry["p"], HALF_LIVES))


def bounded(rows, limit):
    if len(rows) > limit:
        del rows[min(rows, key=lambda key: rows[key]["tick"])]


def touch(rows, key, label, tick, event, amount, progress=False):
    old = rows.get(key)
    weights = pressure(old, tick)
    if progress:
        weights = tuple(value * .45 for value in weights)
    rows[key] = {"label": label, "tick": tick, "event": event, "hits": 1 + (old["hits"] if old else 0),
                 "p": [round(min(24, value + amount), 3) for value in weights],
                 "progress_event": event if progress else (old.get("progress_event") if old else None)}
    bounded(rows, EXPOSURE_LIMIT)


def theme_signature(body):
    common = {"feel", "think", "today", "thought", "seems", "world", "perhaps", "something",
              "quiet", "write", "writing", "wonder", "sense", "make", "rather", "still"}
    words = set()
    for word in terms(body, 72):
        if word in common or not word.isalpha():
            continue
        for suffix in ("ments", "ment", "ness", "ing", "ies", "ed", "es", "s"):
            if word.endswith(suffix) and len(word) - len(suffix) >= 4:
                word = word[:-len(suffix)]
                break
        words.add(word)
    return sorted(int.from_bytes(blake2s(word.encode(), digest_size=4).digest(), "big")
                  for word in sorted(words, key=lambda word: (-len(word), word))[:28])


def overlap(first, second):
    if not first or not second:
        return 0
    shared = len(set(first) & set(second))
    if first == second:
        return 1
    return 2 * shared / (len(first) + len(second)) if shared >= 3 else 0


def new_writing(body, previous):
    if not body:
        return False
    signature = theme_signature(body)
    normalized = " ".join(body.casefold().split())
    return all(normalized != " ".join(text.casefold().split())
               and overlap(signature, theme_signature(text)) < .8 for text in previous)


def use_theme(model, content, tick, event):
    signature = theme_signature(content)
    raw_digest = fingerprint(" ".join(content.casefold().split()))
    themes = model["themes"]
    matches = [(1 if row["digest"] == raw_digest else overlap(signature, row["features"]), key)
               for key, row in themes.items()]
    similarity, nearest = max(matches, default=(0, ""))
    repeated = similarity >= .55
    key = nearest if repeated else str(event)
    old = themes.get(key)
    # Anchor the group to the first observed signature, avoiding gradual topic drift.
    themes[key] = {"features": old["features"] if old else signature,
                   "digest": old["digest"] if old else raw_digest, "tick": tick, "event": event,
                   "hits": 1 + (old["hits"] if old else 0)}
    bounded(themes, THEME_LIMIT)
    return key, repeated


def skill(label, target, kind):
    if kind in PRACTICAL:
        return {"collect": "collecting materials", "plant": "planting", "tend": "plant care",
                "make": "making objects", "craft": "crafting", "place_piece": "arranging made objects"}[kind]
    if kind in WRITING:
        return "writing"
    return label or target


def subject_name(value):
    fields = value.split(" · ", 2)
    return fields[1] if len(fields) > 1 else fields[0]


def action_key(kind, target):
    if kind in LOCAL_READS | ARCHIVE_READS:
        return f"book:{target}"
    if kind in OBSERVATIONS or kind in {"move", "collect", "intent_update", "revise", "finish_draft"}:
        return f"{kind}:{target}"
    return kind


def record(state, actor, *, tick, event, choice, details, place, scene, subject=None,
           journal="", changed_writing=False, purposeful_wait=False):
    """Called in the same transaction as a successful, non-duplicate resident action."""
    kind, _, target = choice.partition(":")
    if kind == "awaken":
        return
    residents = state.setdefault(STATE, {})
    model = residents.setdefault(actor, {"exposures": {}, "themes": {}, "scenes": {}, "engagement": {}})
    entries, scenes = model["exposures"], model["scenes"]
    old_scene = scenes.get(place)
    changed_scene = old_scene is None or old_scene["stamp"] != scene
    scene_ticks = pressure(old_scene, tick)
    scenes[place] = {"stamp": scene, "tick": tick, "event": event,
                     "p": [round((0 if changed_scene else min(20, value + 1)), 3) for value in scene_ticks]}
    bounded(scenes, SCENE_LIMIT)

    reading = kind in LOCAL_READS | ARCHIVE_READS
    titled = details.get("book") or target
    key = action_key(kind, titled)
    progress = (
        (reading and details.get("new_passage") is True)
        or kind in PRACTICAL
        or kind == "finish_draft"
        or (kind in WRITING and changed_writing)
    )
    amount = .25 if key not in entries else 1
    if kind == "reflect":
        theme, repeated = use_theme(model, journal, tick, event)
        touch(entries, "theme:" + theme, "Repeated journal theme", tick, event, float(repeated))
        amount = float(repeated)
        progress = not repeated
    if (kind == "idle" and (changed_scene or purposeful_wait)) or kind == "rest" or progress:
        amount = 0
    if kind in OBSERVATIONS and (key not in entries or entries[key].get("scene") != scene):
        amount = 0
        progress = True
    touch(entries, key, kind, tick, event, amount, progress)
    if kind in OBSERVATIONS:
        entries[key]["scene"] = scene
    touch(entries, f"place:{place}", PLACES[place]["name"], tick, event, 0)
    if subject:
        touch(entries, "subject:" + subject.casefold(), subject, tick, event, amount, progress)

    # An evidenced pattern of completing related activities is a possible interest,
    # never an edit to the resident's own profile or a reward for switching tasks.
    interest = skill(subject, titled, kind) if progress and (reading or kind in PRACTICAL | WRITING) else None
    if interest:
        engaged = model["engagement"]
        interest_key = interest.casefold()
        history = engaged.get(interest_key)
        effective = (history["n"] * math.exp2(-max(0, tick - history["tick"]) / HALF_LIVES[-1])) if history else 0
        engaged[interest_key] = {"label": interest, "n": round(min(20, effective + 1), 3), "tick": tick,
                                 "event": event}
        bounded(engaged, ENGAGEMENT_LIMIT)


def projection(state, actor, choices, scene, known_places, read_books, subjects, plans):
    model = state.get(STATE, {}).get(actor, {})
    entries = model.get("exposures", {})
    tick, place = state["tick"], state["place"]
    recent = sorted(((key, row, pressure(row, tick)) for key, row in entries.items()
                     if not key.startswith(("place:", "subject:", "theme:"))),
                    key=lambda item: (-item[2][0], -item[1]["tick"]))
    repeats = {("reflect_same_theme" if key == "reflect" else key):
               [round(value, 1) for value in weights] for key, _, weights in recent[:3]
               if weights[0] >= 1.6 or weights[1] >= 2.5 or weights[2] >= 3.5}

    options = {}
    for choice in choices if repeats else ():
        kind, _, target = choice.partition(":")
        key = action_key(kind, target)
        if kind == "move" and target not in known_places:
            options.setdefault("unvisited", choice)
        elif kind in LOCAL_READS and kind in {"read", "read_unread"} and target not in read_books:
            subject = subjects.get(target)
            if subject and ("subject:" + subject.casefold()) not in entries:
                options.setdefault("unfamiliar_subject", choice)
            else:
                options.setdefault("unread", choice)
        elif kind in PRACTICAL and key not in entries:
            options.setdefault("untried_practical", choice)
        elif kind in OBSERVATIONS and key not in entries:
            options.setdefault("untried_observation", choice)
    continuations = []
    in_progress = [key.partition(":")[2] for key, entry in sorted(
        entries.items(), key=lambda item: -(item[1].get("progress_event") or 0))
        if key.startswith(("book:", "revise:")) and entry.get("progress_event") and tick - entry["tick"] <= HALF_LIVES[1]]
    targets = [state["activity"].get("resource"),
               *(plan["link"].partition(":")[2] for plan in plans if plan["status"] == "active"), *in_progress]
    for target in dict.fromkeys(targets):
        if not target:
            continue
        valid = next((choice for choice in (f"read_unread:{target}", f"next_page:{target}", f"ia_unread:{target}", f"revise:{target}",
                                            f"finish_draft:{target}") if choice in choices), None)
        if valid:
            continuations.append(valid)
            if len(continuations) == 2:
                break
    engagement = sorted((row for row in model.get("engagement", {}).values()
                         if row["n"] * math.exp2(-max(0, tick - row["tick"]) / HALF_LIVES[-1]) >= 1.6),
                        key=lambda row: (-row["tick"], row["label"]))
    place_scene = model.get("scenes", {}).get(place)
    view = {"repetition_recent_medium_long": repeats,
            "local_scene": ("newly observed" if not place_scene else
                            "changed" if place_scene["stamp"] != scene else "familiar conditions"),
            "possible_discoveries": dict(list(options.items())[:3]),
            "ways_to_continue": continuations[:2],
            "repeated_voluntary_engagement": [row["label"][:48] for row in engagement[:2]]}
    return view
