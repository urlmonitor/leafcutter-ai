"""
MODULE: _ac_reference_fields.py
GOAL: Read id, depends_on and expects_from.ac_id of an AC record in their usual plain
    shapes without a YAML parser, for check_ac_dangling_refs.py (ACS-100a-6).
BUSINESS CONTEXT: Parsing some 6,600 records with the pure-Python YAML loader alone breaks
    the check's time budget, and TQ-600a-11 keeps the C loader out of commit checks.
ARCHITECTURE: One rule: answer only for text the YAML loader is certain to read, with the
    same id and references; anything else returns None and the caller loads it with YAML.
    The accepted shapes are a plain id, a list of plain ids, and mappings of plain, quoted
    or block text. When in doubt, narrow a pattern: a refusal only costs time.
DOC_LINKS:
  - docs/acceptance-criteria/ac-store/ACS-100-structured-requirements/ACS-100a-6.yaml

DECISION HISTORY
# - 2026-12-26 [python-coder]: Created. (#ACS-100a-6)
"""

from __future__ import annotations

import re
from functools import lru_cache

# Line breaks other than "\n", byte order marks and unprintable characters.
_ODD = re.compile("[^\t\n\x20-\x7e\xa0-\u2027\u202a-\ud7ff\ue000-\ufefe\uff00-\ufffd\U00010000-\U0010ffff]")
_ID = r"[A-Za-z]+-[A-Za-z0-9-]*[A-Za-z0-9]"  # always a string to YAML
_END = r"(?:[ ]*(?:#[^\n\t]*)?\n)*\Z"  # nothing but blank and comment lines
_NOTHING = r"(?:[ ]+(?:\[\]|null|~))?[ ]*\n" + _END
_BLOCK_START = re.compile(r"^(?=[A-Za-z_])", re.MULTILINE)
_ID_BLOCK = re.compile(rf"id:[ ]+({_ID})[ ]*\n{_END}")
_NO_DEPENDS = re.compile(r"depends_on:" + _NOTHING)
_DEPENDS_LIST = re.compile(rf"depends_on:[ ]*\n(([ ]*)- {_ID}[ ]*\n(?:\2- {_ID}[ ]*\n)*){_END}")
_DEPENDS_FLOW = re.compile(rf"depends_on:[ ]+\[({_ID}(?:,[ ]*{_ID})*)\][ ]*\n{_END}")
_NO_EXPECTS = re.compile(r"expects_from:" + _NOTHING)
_EXPECTS_OPEN = re.compile(r"expects_from:[ ]*\n(?=([ ]*)(- )?)")
_TRAILER = re.compile(_END)
_AC_ID_VALUE = re.compile(rf"(?:({_ID})|null|~)[ ]*\n")
_PLAIN = r"(?:[^:#\n\t]|:(?![ \t\n])|(?<![ \t])#)*"  # no ": " and no " #"


@lru_cache(maxsize=None)
def _text_value(column: int) -> re.Pattern[str]:
    """Return the pattern of a text value whose key starts in *column*."""
    deeper = " " * (column + 1)
    next_line = rf"\n(?:[ ]*\n)*{deeper}(?![ ]*\n)"
    block = rf"[|>][+-]?[ ]*\n{deeper}([ ]*)(?=\S)[^\n]*\n(?:(?:{deeper}\1[^\n]*|[ ]*)\n)*"
    double = rf'"(?:[^"\\\n]|\\["\\/ nt]|{next_line})*"[ ]*\n'
    single = rf"'(?:[^'\n]|''|{next_line})*'[ ]*\n"
    plain = rf"[A-Za-z(]{_PLAIN}\n(?:(?:[ ]*\n)*{deeper}(?![ ]*\n)(?![ ]*#){_PLAIN}\n)*"
    return re.compile(rf"{block}|{double}|{single}|{plain}|(?:\[\]|\{{\}})[ ]*\n")


def _expects_from(block: str) -> tuple[bool, object]:
    """Return ``(recognised, value)`` for an expects_from block, keeping only ac_id."""
    if _NO_EXPECTS.fullmatch(block):
        return True, None
    opening = _EXPECTS_OPEN.match(block)
    if opening is None or not (opening.group(1) or opening.group(2)):
        return False, None
    indent, is_list = opening.group(1), bool(opening.group(2))
    column = len(indent) + (2 if is_list else 0)
    entry = re.compile(rf"({indent}- |{' ' * column})([A-Za-z_]{{1,64}}):[ ]+")
    items: list[dict[str, str | None]] = []
    position = opening.end()
    while (found := entry.match(block, position)) is not None:
        starts_item = found.group(1).endswith("- ")
        if starts_item != is_list and (starts_item or not items):
            return False, None
        if starts_item or not items:
            items.append({})
        key = found.group(2)
        value = (_AC_ID_VALUE if key == "ac_id" else _text_value(column)).match(block, found.end())
        if value is None:
            return False, None
        if key == "ac_id":
            items[-1][key] = value.group(1)
        position = value.end()
    if not items or not _TRAILER.match(block, position):
        return False, None
    return True, items if is_list else items[0]


def _read_block(block: str) -> tuple[str, object] | None:
    """Return ``(field, value)`` for one top-level block, or None when it is not plain."""
    if found := _ID_BLOCK.fullmatch(block):
        return "id", found.group(1)
    if _NO_DEPENDS.fullmatch(block):
        return "depends_on", None
    if found := _DEPENDS_LIST.fullmatch(block):
        return "depends_on", [line.split("- ", 1)[1].strip() for line in found.group(1).splitlines()]
    if found := _DEPENDS_FLOW.fullmatch(block):
        return "depends_on", [item.strip() for item in found.group(1).split(",")]
    if block.startswith("expects_from:"):
        recognised, value = _expects_from(block)
        return ("expects_from", value) if recognised else None
    return None


def read_plain_fields(snippet: str) -> dict[str, object] | None:
    """Return the fields of *snippet* (the top-level blocks of the three keys), or None.

    None means "not certain": the caller must use the YAML loader. A result always has an id.
    """
    if _ODD.search(snippet):
        return None
    text = snippet if snippet.endswith("\n") else f"{snippet}\n"
    fields: dict[str, object] = {}
    for block in _BLOCK_START.split(text):
        if not block:
            continue
        read = _read_block(block)
        if read is None:
            return None
        fields[read[0]] = read[1]  # a repeated key: the last one wins, as in YAML
    return fields if "id" in fields else None
