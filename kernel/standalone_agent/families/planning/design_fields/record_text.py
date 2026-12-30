"""
MODULE: kernel.standalone_agent.families.planning.design_fields.record_text
GOAL: Set or remove top-level fields of one requirement record's text, or set one value inside
    a field, and leave every other byte as it is.
BUSINESS CONTEXT: DK-900d-2-v. A person reads the change of a record at the gate; a reflowed
    text or a lost comment hides what really changed.
ARCHITECTURE: Pure functions over the exact text. Where a field stands is asked of the YAML
    composer, never of a line pattern; written reads every new text back before it is used.
    Remarks on or below a replaced field's own lines go with it. Nothing here knows a role: which
    fields one may write is the caller's business. The kernel cannot import
    scripts/ac_store/_ac_record_text.py, which edits one field of a file by the same rules.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
import logging
import re
from typing import Any

import yaml

from kernel.standalone_agent.errors import OutputRejectedError
from kernel.standalone_agent.families.planning import store

logger = logging.getLogger(__name__)

_WIDTH = 100
_PLAIN = re.compile(r"[A-Za-z][\w-]*(?:[./][\w-]+)*\.[A-Za-z]\w*", re.ASCII)


def _dumped(data: dict[str, Any], **options: Any) -> str:
    """The data as YAML; with escapes where plain letters would not be read back the same, as
    with the line break U+0085."""
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, **options)
    if _says(text) == data:
        return text
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=False, **options)


def _rendered(field: str, value: Any, ending: str) -> str:
    """One field as YAML lines."""
    return _dumped({field: value}, width=_WIDTH).replace("\n", ending)


def _scalar(value: str) -> str:
    """A text as one YAML word, in quotes unless it is a plain path."""
    if _PLAIN.fullmatch(value):
        return value
    return yaml.safe_dump(value, default_style='"', width=float("inf")).strip()


def with_inner(text: str, field: str, key: str, value: str) -> str | None:
    """Return the record's text with one text value inside a mapping field set.

    Args:
        text: The record's exact text.
        field: The top-level field.
        key: The key in it; one it does not hold is added as its last.
        value: The new text.

    Returns:
        str | None: The new text, or None where the value cannot be set in place.
    """
    node = yaml.compose(text, Loader=yaml.SafeLoader)
    pairs = node.value if isinstance(node, yaml.MappingNode) else []
    held = next((item for name, item in pairs if name.value == field), None)
    if not isinstance(held, yaml.MappingNode):
        return None
    old = next((item for name, item in held.value if name.value == key), None)
    if old is not None:
        if not isinstance(old, yaml.ScalarNode) or old.style in ("|", ">"):
            return None
        start, stop = old.start_mark.index, old.end_mark.index
        gap = " " if text[start - 1] == ":" else ""
        return text[:start] + gap + _scalar(value) + text[stop:]
    entry = f"{key}: {_scalar(value)}"
    if held.flow_style:
        stop = held.end_mark.index - 1  # before the closing brace
        return text[:stop] + (", " if held.value else "") + entry + text[stop:]
    first = held.value[0][0].start_mark
    begin = first.index - first.column
    after = [name.start_mark.index for name, _ in pairs if name.start_mark.index > begin]
    limit = min(after, default=len(text))
    stop = begin + _own_lines(text[begin:limit])
    ending = "\r\n" if "\r\n" in text else "\n"
    head = text[:stop] if text[:stop].endswith("\n") else text[:stop] + ending
    return head + " " * first.column + entry + ending + text[stop:]


def _own_lines(chunk: str) -> int:
    """The length of a field's own lines in ``chunk``: what follows its value stays."""
    lines = chunk.split("\n")
    end = len(lines) - 1 if lines[-1] == "" else len(lines)
    while end > 1 and (not lines[end - 1].strip() or lines[end - 1].startswith("#")):
        end -= 1
    return min(len(chunk), sum(len(line) + 1 for line in lines[:end]))


def with_fields(
    text: str | None, changes: Mapping[str, Any], removed: Collection[str] = (),
) -> str | None:
    """Return the record's text with some top-level fields set and others removed.

    Args:
        text: The record's exact text, with its own line endings; None stays None.
        changes: Field to new value; a field the record does not hold is added at the end.
        removed: Fields to take out.

    Returns:
        str | None: The new text, or None for a record not written as plain ``field: value`` lines.
    """
    if text is None:
        return None
    node = yaml.compose(text, Loader=yaml.SafeLoader)
    if not isinstance(node, yaml.MappingNode) or node.flow_style:
        return None
    ending = "\r\n" if "\r\n" in text else "\n"
    starts = [text.rfind("\n", 0, key.start_mark.index) + 1 for key, _ in node.value]
    names = [key.value for key, _ in node.value]
    for index in reversed(range(len(names))):
        name = names[index]
        if name not in changes and name not in removed:
            continue
        start = starts[index]
        stop = starts[index + 1] if index + 1 < len(starts) else len(text)
        stop = start + _own_lines(text[start:stop])
        new = "" if name in removed else _rendered(name, changes[name], ending)
        text = text[:start] + new + text[stop:]
    added = "".join(_rendered(name, value, ending)
                    for name, value in changes.items() if name not in names)
    if added and not text.endswith("\n"):
        text += ending
    return text + added


def _says(text: str) -> Any:
    """What a record's text says, or None when it cannot be read."""
    try:
        return store.normalised(yaml.safe_load(text))
    except (yaml.YAMLError, ValueError) as exc:
        logger.warning("an edited record cannot be read back: %s", type(exc).__name__)
        return None


def _tried(way: Callable[[], str | None]) -> str | None:
    """The text one way of editing gives, or None when it cuts through what YAML joins, such as
    a name used elsewhere."""
    try:
        return way()
    except yaml.YAMLError as exc:
        logger.info("a record cannot be edited this way: %s", type(exc).__name__)
        return None


def written(
    text: str, before: dict[str, Any], changes: dict[str, Any], removed: Collection[str] = (),
    inner: tuple[str, str, str] | None = None,
) -> str:
    """Return the record's text with its changes, every other byte kept where its layout allows.

    Args:
        text: The record's exact text.
        before: What that text says.
        changes: Field to new value.
        removed: Fields to take out.
        inner: A mapping field, a key in it and the text to set there.

    Returns:
        str: The edited text; the whole record written anew when it cannot be edited in place.

    Raises:
        OutputRejectedError: If no text of the record would be read back as what was asked for.
    """
    if not changes and not removed and inner is None:
        return text
    wanted = {**{key: value for key, value in before.items() if key not in removed}, **changes}
    ways = [lambda: with_fields(text, changes, removed)]
    if inner is not None:
        field, key, value = inner
        wanted[field] = whole = {**before[field], key: value}
        ways = [lambda: with_fields(with_inner(text, field, key, value), changes, removed),
                lambda: with_fields(text, {**changes, field: whole}, removed)]
    for way in ways:
        edited = _tried(way)
        if edited is not None and _says(edited) == wanted:
            return edited
    logger.warning("record %s is written anew: its layout cannot be edited", before.get("id"))
    anew = _dumped(wanted)
    found = _says(anew) or {}
    if found == wanted:
        return anew
    lost = [name for name in wanted if found.get(name) != wanted[name]]
    error = OutputRejectedError(
        f"{before.get('id')}: these fields cannot be stored as they are: {', '.join(lost)}")
    error.content_findings = str(error)
    raise error


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: New module. (#DK-900d-2-v)
# ====================================================================
