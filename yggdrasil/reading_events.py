"""Factual presentation of committed reading events; original event rows stay intact."""

import re

READS = {"read", "read_unread", "next_page", "previous_page", "open_bookmark"}


def display(kind, summary, details):
    if kind not in READS or not isinstance(details, dict):
        return summary
    title = details.get("book_title")
    if not isinstance(title, str) or not title:
        match = re.fullmatch(r"Opened (.+) to read\.", summary or "")
        title = match.group(1) if match else None
    if not title:
        return summary
    page = details.get("page")
    marker = details.get("new_passage")
    first_open = details.get("first_open") is True or (details.get("first_open") is None and
                 kind == "read" and page == 1 and marker is True)
    if marker is False:
        label = "Revisited previously read passage"
    elif marker is True and details.get("completed_book") is True:
        label = "Opened and completed book" if first_open else "Completed book"
    elif first_open:
        label = "Opened book"
    elif marker is not True:
        label = "Read"
    else:
        label = "Continued reading"
    parts = [f'{label} "{title}"']
    if type(page) is int and page > 0:
        total = details.get("total_passages")
        parts.append(f"Passage {page}" + (f" of {total}" if type(total) is int and total > 0 else ""))
    percent = details.get("reading_percent")
    if type(percent) in (int, float) and 0 <= percent <= 100:
        parts.append(f"{percent:g}% encountered")
    if marker is True:
        parts.append("New material")
    elif marker is False:
        parts.append("Previously encountered material")
    return " — ".join(parts) + "."
