"""
MODULE: _ac_record_text
GOAL: Byte-level locating and editing of ONE top-level field of an AC YAML record
    text, so every byte outside the field's own lines survives unchanged.
BUSINESS CONTEXT: AC records are edited by tools that must never corrupt a
    requirement (KI-ACS-20260925, KI-BO-003, KI-BO-022, KI-ACS-017). Top-level
    keys and value extents come from the YAML composer, never from a line
    pattern, so key-shaped text inside prose, a quoted scalar or a comment is
    never mistaken for a key.
ARCHITECTURE: Pure functions over ``str`` (the file bytes decoded as UTF-8
    with no newline translation). ``load_mapping`` composes the document;
    ``replace_field`` / ``append_item`` return the candidate text;
    ``check_candidate`` proves the candidate by loading it. Refusals are raised
    as ``Refusal`` and turned into answers by ac_record.py (the only entry; no
    caller imports this module to write). No I/O happens here.

DECISION HISTORY:
  - 2026-12-21 [python-coder/ACS-1800a]: Created. Field extent = the key's line
    start up to the end of the line holding the value node's last content, so
    column-0 comments after the value and the next key stay untouched.
    (#TICKETLESS reason=acs-1800a-ac-driven-no-ticket-file)
  - 2026-12-22 [python-coder/ACS-1800a]: A clipped/stripped block scalar's extent
    now excludes the blank lines the parser's end mark swallows (keep chomping
    ``+`` excepted), and a one-line flow list replaced by a non-empty list stays
    a one-line flow list. (#TICKETLESS reason=acs-1800a-ac-driven-no-ticket-file)
"""

from __future__ import annotations

import re
from typing import Any

import yaml

_WIDTH = 1 << 30
_LINE_RE = re.compile(r"[^\n]*\n|[^\n]+")


class Refusal(Exception):
    """A request the writer declines; carries the answer outcome and reason."""

    def __init__(self, outcome: str, reason: str, **extra: Any) -> None:
        """Store the outcome name, the reason and any extra answer fields."""
        super().__init__(reason)
        self.outcome = outcome
        self.reason = reason
        self.extra = extra


class _Dumper(yaml.SafeDumper):
    """Safe dumper that writes multi-line strings as literal blocks when possible."""


def _represent_str(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _represent_str)


def load_record(text: str) -> Any:
    """Load *text* with the safe loader; a construction error (bad date, huge int) is a YAMLError."""
    try:
        return yaml.load(text, Loader=yaml.SafeLoader)
    except (ValueError, TypeError, OverflowError) as exc:
        message = f"a value cannot be constructed: {exc}"
        raise yaml.YAMLError(message) from exc


def load_mapping(text: str) -> yaml.MappingNode:
    """Compose *text* and return its top-level mapping node (Refusal if it is not one)."""
    node = yaml.compose(text, Loader=yaml.SafeLoader)
    if not isinstance(node, yaml.MappingNode):
        raise Refusal("refused_not_a_record", "the record is not a top-level mapping")
    return node


def record_id(mapping: yaml.MappingNode) -> str | None:
    """Return the loaded top-level ``id`` scalar of *mapping*, or None."""
    for key, value in mapping.value:
        if isinstance(key, yaml.ScalarNode) and key.value == "id" and isinstance(value, yaml.ScalarNode):
            return value.value
    return None


def _ending(line: str) -> str:
    if line.endswith("\r\n"):
        return "\r\n"
    return "\n" if line.endswith("\n") else ""


def _first_ending(text: str) -> str:
    pos = text.find("\n")
    return "\r\n" if pos > 0 and text[pos - 1] == "\r" else "\n"


def _line_start(text: str, idx: int) -> int:
    return text.rfind("\n", 0, idx) + 1


def _line_end_after(text: str, idx: int) -> int:
    if idx > 0 and text[idx - 1] == "\n":
        return idx
    pos = text.find("\n", idx)
    return len(text) if pos < 0 else pos + 1


def _scalar_end(text: str, node: yaml.Node) -> int:
    """End of a scalar; a clipped/stripped block scalar excludes the blank lines after its text."""
    end = node.end_mark.index
    start = node.start_mark.index
    if getattr(node, "style", None) not in ("|", ">"):
        return end
    header_end = text.find("\n", start)
    if "+" in text[start:len(text) if header_end < 0 else header_end]:
        return end  # keep chomping: the trailing blank lines are part of the value
    while end > start:
        line_start = _line_start(text, end - 1)
        if text[line_start:end].strip():
            break
        end = line_start
    return end


def _node_end(text: str, node: yaml.Node) -> int:
    if isinstance(node, yaml.SequenceNode) and node.value:
        return _node_end(text, node.value[-1])
    if isinstance(node, yaml.MappingNode) and node.value:
        return _node_end(text, node.value[-1][1])
    return _scalar_end(text, node)


def _find_pair(mapping: yaml.MappingNode, field: str) -> int | None:
    hits = [
        i for i, (key, _) in enumerate(mapping.value)
        if isinstance(key, yaml.ScalarNode) and key.value == field
    ]
    if len(hits) > 1:
        raise Refusal("refused_duplicate_key", f"the top-level key {field} appears more than once", key=field)
    return hits[0] if hits else None


def _extent(text: str, mapping: yaml.MappingNode, idx: int) -> tuple[int, int]:
    key, value = mapping.value[idx]
    start = _line_start(text, key.start_mark.index)
    end = _line_end_after(text, _node_end(text, value))
    if idx + 1 < len(mapping.value):
        end = min(end, _line_start(text, mapping.value[idx + 1][0].start_mark.index))
    return start, max(start, end)


def _dump(data: Any, *, flow: bool = False) -> str:
    return yaml.dump(
        data, Dumper=_Dumper, default_flow_style=flow, allow_unicode=True, sort_keys=False, width=_WIDTH
    )


def _shift(lines: list[str], indent: int, *, first: bool) -> list[str]:
    pad = " " * indent
    return [(pad + ln) if ln and (first or i) else ln for i, ln in enumerate(lines)]


def _render(field: str, value: Any, indent: int) -> list[str]:
    dumped = _dump({field: value})
    lines = (dumped[:-1] if dumped.endswith("\n") else dumped).split("\n")
    return _shift(lines, indent, first=False) if indent else lines


def _lines(chunk: str) -> list[str]:
    return _LINE_RE.findall(chunk)


def _with_endings(new_lines: list[str], old_lines: list[str], fallback: str) -> str:
    endings = [_ending(ln) for ln in old_lines] or [fallback]
    out: list[str] = []
    last_known = fallback
    for n, line in enumerate(new_lines):
        ending = endings[min(n, len(endings) - 1)] or last_known
        last_known = ending
        out.append(line + ending)
    if out and endings[-1] == "" and old_lines:
        out[-1] = new_lines[-1]
    return "".join(out)


def _list_indent(text: str, node: yaml.Node) -> int:
    if isinstance(node, yaml.SequenceNode) and not node.flow_style:
        idx = node.start_mark.index
        return idx - _line_start(text, idx)
    return 0


def _append_key(text: str, field: str, value: Any) -> str:
    first = _first_ending(text)
    body = text if (not text or text.endswith("\n")) else text + first
    return body + "".join(ln + first for ln in _render(field, value, 0))


def _stays_flow(text: str, old: yaml.Node, value: Any) -> bool:
    """True when a non-empty list replaces a one-line flow list, which keeps its layout."""
    if not (isinstance(value, list) and value):
        return False
    if not (isinstance(old, yaml.SequenceNode) and old.flow_style and old.value):
        return False
    return "\n" not in text[old.start_mark.index:old.end_mark.index]


def replace_field(text: str, mapping: yaml.MappingNode, field: str, value: Any) -> str:
    """Return *text* with top-level *field* set to *value* (appended when absent)."""
    idx = _find_pair(mapping, field)
    if idx is None:
        return _append_key(text, field, value)
    start, end = _extent(text, mapping, idx)
    old_node = mapping.value[idx][1]
    if _stays_flow(text, old_node, value):
        rendered = [f"{field}: {_dump(value, flow=True).rstrip(chr(10))}"]
    else:
        indent = _list_indent(text, old_node) if isinstance(value, list) else 0
        rendered = _render(field, value, indent)
    new = _with_endings(rendered, _lines(text[start:end]), _first_ending(text))
    return text[:start] + new + text[end:]


def _flow_insert(text: str, node: yaml.SequenceNode, item: Any) -> str:
    inner = _dump([item], flow=True).strip()[1:-1]
    if node.value:
        pos = _node_end(text, node.value[-1])
        return text[:pos] + ", " + inner + text[pos:]
    pos = node.start_mark.index + 1
    return text[:pos] + inner + text[pos:]


def _block_insert(text: str, node: yaml.SequenceNode, item: Any) -> str:
    end = _line_end_after(text, _node_end(text, node))
    indent = _list_indent(text, node)
    lines = _shift(_dump([item]).rstrip("\n").split("\n"), indent, first=True)
    last = _lines(text[:end])[-1] if end else ""
    ending = _ending(last) or _first_ending(text)
    prefix = "" if _ending(last) else ending
    return text[:end] + prefix + "".join(ln + ending for ln in lines) + text[end:]


def same(left: Any, right: Any) -> bool:
    """Loaded-value equality that does not equate 1, 1.0 and True."""
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        return len(left) == len(right) and all(same(a, b) for a, b in zip(left, right))
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(same(left[k], right[k]) for k in left)
    return type(left) is type(right) and left == right


def append_item(text: str, mapping: yaml.MappingNode, field: str, item: Any) -> str | None:
    """Return *text* with *item* added to list *field*; None when it is already there."""
    idx = _find_pair(mapping, field)
    if idx is None:
        return _append_key(text, field, [item])
    current = load_record(text).get(field)
    if current is None:
        return replace_field(text, mapping, field, [item])
    if not isinstance(current, list):
        raise Refusal("refused_not_a_list", f"the field {field} is not a list", field=field)
    if any(same(item, existing) for existing in current):
        return None
    node = mapping.value[idx][1]
    if not isinstance(node, yaml.SequenceNode):
        raise Refusal("refused_candidate_check", f"the list {field} has a layout the writer cannot extend",
                      differing_fields=[field])
    return _flow_insert(text, node, item) if node.flow_style else _block_insert(text, node, item)


def check_candidate(old_text: str, new_text: str, field: str, expected: Any) -> None:
    """Load both texts; Refusal unless only *field* changed and it reads back as *expected*."""
    old = load_record(old_text)
    try:
        new = load_record(new_text)
    except yaml.YAMLError as exc:
        raise Refusal("refused_candidate_check",
                      f"the change to {field} did not read back as a valid record: {exc}",
                      differing_fields=[field]) from exc
    if not isinstance(new, dict):
        raise Refusal("refused_candidate_check", f"the change to {field} did not read back as a valid record: "
                      "not a mapping", differing_fields=[field])
    differing = sorted(k for k in {*old, *new} if k != field and old.get(k) != new.get(k))
    if differing:
        raise Refusal("refused_candidate_check",
                      f"the change to {field} would also alter: " + ", ".join(differing),
                      differing_fields=differing)
    if new.get(field) != expected:
        raise Refusal("refused_candidate_check", f"the value of {field} does not read back as given",
                      differing_fields=[field])


def storable(value: Any) -> bool:
    """True when *value* holds no lone surrogate and so can be written as UTF-8."""
    if isinstance(value, str):
        return not re.search("[\ud800-\udfff]", value)
    if isinstance(value, list):
        return all(storable(v) for v in value)
    if isinstance(value, dict):
        return all(storable(k) and storable(v) for k, v in value.items())
    return True
