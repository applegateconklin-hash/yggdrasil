"""Lantern Gate: an original, deterministic three-step text game."""

import json
from pathlib import Path

SAVE = Path("save.json")
DEFAULT = {"turn": 0, "lantern": False, "lit": False, "won": False}


def load():
    if not SAVE.exists():
        return DEFAULT.copy()
    return json.loads(SAVE.read_text(encoding="utf-8"))


def save(state):
    temporary = SAVE.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
    temporary.replace(SAVE)


state = load()
print("LANTERN GATE")
print("A dark crossing waits beyond the courtyard. Commands: look, take, light, cross, reset, quit.")
if state["won"]:
    print("Your earlier victory is saved. Type reset to replay.")

while True:
    command = input("gate> ").strip().lower()
    state["turn"] += 1
    if command == "look":
        print("A brass lantern rests on a stone. The gate opens for a carried flame.")
    elif command == "take":
        state["lantern"] = True
        print("You take the brass lantern.")
    elif command == "light":
        if state["lantern"]:
            state["lit"] = True
            print("The lantern glows amber.")
        else:
            print("You need the lantern first.")
    elif command == "cross":
        if state["lit"]:
            state["won"] = True
            print("The gate opens. You crossed safely. Victory!")
        else:
            print("The gate stays closed. Carry a lit lantern.")
    elif command == "reset":
        state = DEFAULT.copy()
        print("The courtyard is ready for another journey.")
    elif command == "quit":
        save(state)
        print("Progress saved. Goodbye.")
        break
    else:
        print("Unknown command. Try look, take, light, cross, reset or quit.")
    save(state)
