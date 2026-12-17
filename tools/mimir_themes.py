"""Conservative journal-topic recurrence diagnostic; never used for decisions."""

import re

from yggdrasil.memory import STOP_WORDS


GENERAL = {"feel", "feels", "felt", "think", "thought", "write", "wrote", "keep", "kept",
           "return", "returned", "again", "perhaps", "might", "also", "still", "seems",
           "something", "nothing", "today", "note", "notes", "journal", "entry"}


def topic_terms(body):
    """Extract recurring content words without using an authored title."""
    return {word for word in re.findall(r"\w{4,64}", body.casefold())[:300]
            if word not in STOP_WORDS | GENERAL}


def same_topic(first, second):
    """Flag clear topical overlap; this is not a semantic embedding or a verdict."""
    a, b = topic_terms(first), topic_terms(second)
    shared = a & b
    return len(shared) >= 3 and len(shared) / max(1, min(len(a), len(b))) >= .3


def recurrent_topics(bodies, window=32):
    prior = []
    repeats = 0
    for body in bodies:
        repeats += any(same_topic(body, earlier) for earlier in prior[-window:])
        prior.append(body)
    return repeats
