"""
MODULE: kernel.graphs.build_run.file_choice.record
GOAL: Read what the search needs from a requirement record, whatever someone wrote into it.
BUSINESS CONTEXT: DK-900b-6-i. One odd record among thousands must not stop the search of its
    siblings, nor a measurement over months of history.
ARCHITECTURE: The YAML events are turned into plain values here. Every scalar stays text, so
    no date or number can fail to convert; aliases and deep nesting are refused, so a small
    record cannot grow without bound.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import yaml

_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_DEEPEST = 50
_EMPTY = frozenset({"", "~", "null", "Null", "NULL"})
_ODD_KEY = "a key is a list or a mapping"
_ALIAS = "it uses a YAML alias"
_TOO_DEEP = f"it is nested more than {_DEEPEST} levels deep"
_NO_MAPPING = "it is not one YAML mapping"

#: Fields that say nothing about the work, or that were derived from the list of files.
_LEFT_OUT = frozenset({
    "declared_files", "file_findings", "file_findings_opened_files", "test_design_opened_files",
    "id", "created", "amended_by", "covered_by", "implemented_by", "notes"})


class UnreadableRecordError(ValueError):
    """The text is no record the search can read; the message says why."""


def _scalar(event: yaml.ScalarEvent) -> str | None:
    """A scalar as text; None for an empty field."""
    return None if event.implicit[0] and event.value in _EMPTY else event.value


def _closed(event: yaml.Event, items: list[Any]) -> Any:
    """The value of a finished list or mapping."""
    if isinstance(event, yaml.SequenceEndEvent):
        return items
    keys = items[::2]
    if not all(key is None or isinstance(key, str) for key in keys):
        raise UnreadableRecordError(_ODD_KEY)
    return dict(zip(keys, items[1::2], strict=True))


def _values(text: str) -> list[Any]:
    """The documents of a YAML text as lists, mappings and texts."""
    open_items: list[list[Any]] = [[]]
    for event in yaml.parse(text, Loader=_LOADER):
        if isinstance(event, yaml.AliasEvent):
            raise UnreadableRecordError(_ALIAS)
        if isinstance(event, yaml.CollectionStartEvent):
            if len(open_items) > _DEEPEST:
                raise UnreadableRecordError(_TOO_DEEP)
            open_items.append([])
        elif isinstance(event, yaml.CollectionEndEvent):
            items = open_items.pop()
            open_items[-1].append(_closed(event, items))
        elif isinstance(event, yaml.ScalarEvent):
            open_items[-1].append(_scalar(event))
    return open_items[0]


def parse_record(raw: bytes) -> dict[str | None, Any]:
    """Read a requirement record; UnreadableRecordError when it is none."""
    try:
        documents = _values(raw.decode("utf-8", "replace"))
    except yaml.YAMLError as exc:
        reason = f"it is not valid YAML: {' '.join(str(exc).split())}"
        raise UnreadableRecordError(reason) from exc
    if len(documents) != 1 or not isinstance(documents[0], dict):
        raise UnreadableRecordError(_NO_MAPPING)
    return documents[0]


def texts(value: Any) -> Iterator[str]:
    """Every value inside a field of a record."""
    if isinstance(value, dict):
        for item in value.values():
            yield from texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from texts(item)
    elif value is not None:
        yield value


def requirement_text(record: dict[str | None, Any]) -> str:
    """The text of the record the search reads."""
    return "\n".join(text for key, value in record.items() if key not in _LEFT_OUT
                     for text in texts(value))


def declared_files(record: dict[str | None, Any]) -> list[str]:
    """The paths of declared_files; [] when the record has no such list."""
    listed = record.get("declared_files")
    paths = [item.get("path") if isinstance(item, dict) else item
             for item in (listed if isinstance(listed, list) else [])]
    return list(dict.fromkeys(path for path in paths if isinstance(path, str)))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: Split from search.py. The YAML library's own conversion crashed
#   on impossible dates and hung on nested aliases. (#DK-900b-6-i)
# ====================================================================
