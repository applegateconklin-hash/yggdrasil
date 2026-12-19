"""Small original, bounded reference for the supported WASI Python profile."""

from __future__ import annotations


_TOPICS = {
    "input": {
        "title": "Reading player input", "module": "builtins", "functions": ["input(prompt)"],
        "excerpt": "input(prompt) shows a prompt and waits for one line. The result is a string. Convert it explicitly if a number is needed. This adapter reports a waiting state for input() calls.",
        "example": "answer = input('Move? ').strip().lower()\nprint('You chose', answer)",
    },
    "print": {
        "title": "Standard output and error", "module": "builtins", "functions": ["print(*values, file=...)"],
        "excerpt": "print writes text to standard output by default. Pass file=sys.stderr for a diagnostic. Output is bounded and paginated by the adapter.",
        "example": "import sys\nprint('Welcome')\nprint('debug: ready', file=sys.stderr)",
    },
    "exceptions": {
        "title": "Exceptions and tracebacks", "module": "builtins", "functions": ["try/except", "raise"],
        "excerpt": "An uncaught exception ends this execution and produces the interpreter's traceback on standard error. Edit the source and run it again; saved project files survive.",
        "example": "try:\n    value = int(input('Number? '))\nexcept ValueError:\n    print('Use digits.')",
    },
    "json": {
        "title": "JSON save files", "module": "json", "functions": ["json.load", "json.dump", "json.loads", "json.dumps"],
        "excerpt": "JSON represents simple game state with strings, numbers, lists and dictionaries. Open a relative file inside the current project. A saved file is durable after execution finishes within quota.",
        "example": "import json\nwith open('save.json', 'w', encoding='utf-8') as f:\n    json.dump({'turn': 2}, f)",
    },
    "pathlib": {
        "title": "Project paths", "module": "pathlib", "functions": ["Path.read_text", "Path.write_text", "Path.exists"],
        "excerpt": "Relative paths refer to the current project. Only the disposable project tree and a copy of the standard library are available to the WASI guest. Use adapter file operations for revision checks.",
        "example": "from pathlib import Path\np = Path('notes.txt')\np.write_text('a clue', encoding='utf-8')",
    },
    "random": {
        "title": "Random choices", "module": "random", "functions": ["random.Random", "Random.randint", "Random.choice"],
        "excerpt": "Create a Random instance with an explicit seed when a game or test needs repeatable results. The module's default generator is not a cryptographic source.",
        "example": "import random\nrng = random.Random(7)\nprint(rng.randint(1, 6))",
    },
    "modules": {
        "title": "Supported module discovery", "module": "runtime", "functions": [],
        "excerpt": "The WASI build includes Python's pure Python standard library and selected compiled modules. This profile supports builtins, json, pathlib, random, math, collections, itertools and traceback. Native extension availability varies by pinned build. Host networking, subprocesses, clipboard, printing and world mutations have no granted capability.",
        "example": "import json, math\nprint(math.sqrt(9))",
    },
}


class ReferenceLibrary:
    version = "YGG-PY-WASI-REF-1 / CPython 3.13.15"

    @staticmethod
    def topics():
        return [{"id": key, "title": value["title"], "module": value["module"]}
                for key, value in sorted(_TOPICS.items())]

    @staticmethod
    def search(keyword: str):
        if not isinstance(keyword, str) or not 1 <= len(keyword) <= 80:
            raise ValueError("Search term must be 1 to 80 characters")
        needle = keyword.casefold()
        return [entry for entry in ReferenceLibrary.topics()
                if needle in entry["title"].casefold() or needle in entry["module"].casefold()
                or needle in _TOPICS[entry["id"]]["excerpt"].casefold()][:12]

    @staticmethod
    def get(topic: str):
        if topic not in _TOPICS:
            raise ValueError("Unknown reference topic")
        return {"id": topic, **_TOPICS[topic]}
