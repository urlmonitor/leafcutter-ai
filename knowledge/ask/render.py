"""MODULE: knowledge.ask.render
GOAL: Print an answer as short plain lines.
BUSINESS CONTEXT: People and agents read the answer directly; nobody should have to parse JSON.
ARCHITECTURE: Pure text formatting over an Answer; no retrieval and no git.
"""

from __future__ import annotations

import re

from knowledge.ask.questions import REQUIREMENT, Answer
from knowledge.contracts import Entity

_HEADINGS = {
    "tests": "Tests declared for",
    "adrs": "Decisions (ADRs) assigned to",
    "dependents": "Requirements that directly depend on",
    "tree": "Requirements below",
}
_NOTES = {
    "tests": "Declared links, not test results.",
    "dependents": "Direct declared dependencies only; code that uses it is not covered.",
}
_IN_FORCE = ("active", "accepted")
_ROMAN = {n: i for i, n in enumerate("i ii iii iv v vi vii viii ix x xi xii".split(), start=1)}


def _order(entity: Entity) -> list[tuple[int, int, str]]:
    """Sort identities the way people count: 2 before 10, and iv before v.

    Args:
        entity: Record to place.

    Returns:
        list[tuple[int, int, str]]: Comparable parts of the identity.
    """
    parts: list[tuple[int, int, str]] = []
    for word in entity.canonical_id.split("-"):
        if word in _ROMAN:
            parts.append((0, _ROMAN[word], ""))
            continue
        for piece in re.findall(r"\d+|\D+", word):
            parts.append((0, int(piece), "") if piece.isdecimal() else (1, 0, piece))
    return parts


def _line(entity: Entity) -> str:
    """Describe one record on one line.

    Args:
        entity: Record to describe.

    Returns:
        str: Identity, level and work status of a requirement, a status that is not in force, title.
    """
    words = [entity.canonical_id]
    facts = [entity.properties.get(name) for name in ("level", "work_status")] if entity.kind == REQUIREMENT else []
    status = str(entity.properties.get("status") or "")
    if entity.kind in {REQUIREMENT, "ADR"} and not status.lower().startswith(_IN_FORCE):
        facts.append(status)
    shown = ", ".join(str(fact) for fact in facts if fact)
    if shown:
        words.append(f"[{shown}]")
    if entity.title and not entity.canonical_id.endswith(entity.title):
        words.append(" ".join(entity.title.split()))
    return " ".join(words)


def _tree(answer: Answer) -> list[str]:
    """Indent every record below its parent.

    Args:
        answer: Tree answer.

    Returns:
        list[str]: One line per record, parents before children.
    """
    children: dict[str, list[Entity]] = {}
    for entity in sorted(answer.records, key=_order):
        children.setdefault(str(entity.properties.get("structural_parent")), []).append(entity)
    lines = []
    stack = [(entity, 1) for entity in reversed(children.get(answer.subject.canonical_id, []))]
    while stack:
        entity, depth = stack.pop()
        lines.append("  " * depth + _line(entity))
        stack += [(child, depth + 1) for child in reversed(children.get(entity.canonical_id, []))]
    return lines


def _nothing(answer: Answer) -> str:
    """Say that the record exists but has no such connection.

    Args:
        answer: Answer without records.

    Returns:
        str: One line, with the next question to ask where there is one.
    """
    text = "None declared."
    if answer.question == "tests" and answer.subject.properties.get("has_children"):
        text += f" Its parts may have tests: ask 'tree {answer.subject.canonical_id}', then 'tests' for a part."
    if answer.twin:
        text += f" There is also a component '{answer.twin}'; ask for that one too."
    return text


def render(answer: Answer, version: str) -> str:
    """Format the whole answer.

    Args:
        answer: Records found for the question.
        version: Repository identity and the phrase from ``freshness.describe``.

    Returns:
        str: Heading, one line per record, then count, gaps and the graph's version.
    """
    lines = [f"{_HEADINGS[answer.question]} {_line(answer.subject)}"]
    if answer.question == "tree":
        lines += _tree(answer)
    else:
        lines += ["  " + _line(entity) for entity in sorted(answer.records, key=_order)]
        lines += [f"  {path} (declared, but not in the graph)" for path in answer.unlinked]
    note = _NOTES.get(answer.question, "")
    count = len(answer.records) + len(answer.unlinked)
    if count:
        lines.append(f"{count} found. {note}".rstrip())
    elif not answer.gaps:
        lines.append(_nothing(answer))
    lines += [f"INCOMPLETE: {gap}." for gap in answer.gaps]
    lines.append(f"Graph: {version}. Unmerged work is not included.")
    return "\n".join(lines)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-23 12:00 [main-session]: Plain lines, with gaps and graph version always stated. (#KM-400g-1, #KM-400g-2)
