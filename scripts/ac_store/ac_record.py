"""
MODULE: ac_record
GOAL: The one writer of AC YAML records: set one top-level field, or add one item
    to a list field, of one record chosen by its id, byte-exact, atomic,
    re-parse-verified, answering with one JSON document.
BUSINESS CONTEXT: Requirement changes must land exactly as reported, or not at
    all (ACS-1800). Replaces the per-tool YAML writers that corrupted records
    (KI-ACS-20260925, KI-BO-003, KI-BO-022, KI-ACS-017).
ARCHITECTURE: Public entries ``set_field`` / ``add_item`` (in process) and
    ``main(argv)`` (command ``set-field`` / ``add-item``). No input names a
    record location: the store is <R>/docs/acceptance-criteria for the nearest
    ancestor-or-self R of the working directory, and the record is the file
    whose loaded top-level id equals the requested id. Text editing lives in
    the sibling module _ac_record_text.py. The temporary copy is written next
    to the record under a name not ending in .yaml, then swapped in by
    os.replace. No exception reaches a caller; every outcome is an answer.

DECISION HISTORY:
  - 2026-12-21 [python-coder/ACS-1800a]: Created with ACS-1800a-1..5. The
    ``evidence`` and ``wait_limit_seconds`` parameters are accepted and
    reserved for ACS-1800b (locking) and ACS-1800d (authority); they have no
    effect yet. (#TICKETLESS reason=acs-1800a-ac-driven-no-ticket-file)
  - 2026-12-22 [python-coder/ACS-1800a]: Every answer, refusals included, now
    carries the record ``id`` (``_answer`` takes it first); ``set_field``
    docstring states the byte-exact preservation guarantee the tests prove.
    (#TICKETLESS reason=acs-1800a-ac-driven-no-ticket-file)
"""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

import yaml

from _ac_record_text import (
    Refusal,
    append_item as _text_append_item,
    check_candidate,
    load_mapping,
    record_id,
    replace_field as _text_replace_field,
    storable,
)

logger = logging.getLogger(__name__)

_STORE_PARTS = ("docs", "acceptance-criteria")
_SCHEMA_REL = ("config", "ac_store_schema.json")
_COMMANDS = {
    "set-field": ("--id", "--field", "--value-json", "--evidence-json", "--wait-limit"),
    "add-item": ("--id", "--field", "--item-json", "--evidence-json", "--wait-limit"),
}
_SUCCESS = ("landed", "already_set")


def _answer(ac_id: Any, outcome: str, reason: str = "", **extra: Any) -> dict[str, Any]:
    """Build one answer; every answer, refusals included, carries the record ``id``."""
    answer: dict[str, Any] = {"outcome": outcome, "id": ac_id}
    if reason:
        answer["reason"] = reason
    answer.update(extra)
    return answer


def _find_store(start: Path) -> Path | None:
    for base in (start, *start.parents):
        candidate = base.joinpath(*_STORE_PARTS)
        if candidate.is_dir():
            return candidate
    return None


def _known_fields() -> set[str]:
    schema = Path(__file__).resolve().parent.parent.parent.joinpath(*_SCHEMA_REL)
    try:
        data = json.loads(schema.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("ac_record: cannot read the store schema %s: %s", schema, exc)
        raise Refusal("refused_schema_unreadable", f"the store schema {schema} cannot be read") from exc
    return set(data.get("properties", {}))


def _matches(path: Path, ac_id: str) -> bool:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        logger.warning("ac_record: cannot read %s: %s", path, exc)
        return False
    if ac_id.encode("utf-8") not in raw:
        return False
    try:
        return record_id(load_mapping(raw.decode("utf-8"))) == ac_id
    except (UnicodeDecodeError, yaml.YAMLError, Refusal) as exc:
        logger.warning("ac_record: skipping unreadable record %s: %s", path, exc)
        return False


def _locate(store: Path, ac_id: str) -> Path:
    hits = sorted(p for p in store.rglob("*.yaml") if p.is_file() and _matches(p, ac_id))
    if not hits:
        raise Refusal("refused_unknown_id", f"no record carries the id {ac_id}")
    if len(hits) > 1:
        names = ", ".join(p.relative_to(store).as_posix() for p in hits)
        raise Refusal("refused_duplicate_id", f"the id {ac_id} is carried by more than one file: {names}")
    return hits[0]


def _write_atomic(path: Path, data: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, path.stat().st_mode & 0o7777)
        os.replace(tmp_name, path)
    except OSError:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def _edit(mode: str, ac_id: str, field: str, payload: Any) -> dict[str, Any]:
    if field not in _known_fields():
        raise Refusal("refused_unknown_field", f"{field} is not a field of the AC store schema")
    if not storable(payload):
        raise Refusal("refused_value_not_storable", f"the value for {field} cannot be written as UTF-8 text")
    store = _find_store(Path.cwd())
    if store is None:
        raise Refusal("refused_no_store", "no docs/acceptance-criteria store at or above the working directory")
    path = _locate(store, ac_id)
    old_text = path.read_bytes().decode("utf-8")
    mapping = load_mapping(old_text)
    if mode == "add":
        new_text = _text_append_item(old_text, mapping, field, payload)
        if new_text is None:
            return _answer(ac_id, "already_set", field=field)
        before = yaml.load(old_text, Loader=yaml.SafeLoader).get(field)
        expected = [*(before or []), payload]
    else:
        new_text, expected = _text_replace_field(old_text, mapping, field, payload), payload
    check_candidate(old_text, new_text, field, expected)
    _write_atomic(path, new_text.encode("utf-8"))
    return _answer(ac_id, "landed", field=field, path=path.relative_to(store).as_posix())


def _guarded(mode: str, ac_id: str, field: str, payload: Any, unaccepted: dict[str, Any]) -> dict[str, Any]:
    if unaccepted:
        names = ", ".join(sorted(unaccepted))
        return _answer(ac_id, "refused_input_not_accepted",
                       f"the input {names} is not accepted (requested field {field})")
    try:
        return _edit(mode, ac_id, field, payload)
    except Refusal as refusal:
        return _answer(ac_id, refusal.outcome, refusal.reason, **refusal.extra)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        logger.warning("ac_record: change of %s.%s failed: %s", ac_id, field, exc)
        return _answer(ac_id, "failed_io", f"the change could not be made: {exc}")


def set_field(ac_id: str, field: str, value: Any, *, evidence: Any = None,
              wait_limit_seconds: float = 10.0, **unaccepted: Any) -> dict[str, Any]:
    """Set top-level *field* of the record with id *ac_id* to *value*; return the answer mapping.

    Preservation guarantee: the record file is changed byte-exact outside the changed
    value. Every other byte survives untouched: key order, comments, quoting and other
    formatting, blank lines and each line ending (CRLF or LF), so the diff is only the
    lines of the changed field. The result is re-parsed and verified before the swap.
    Every answer, refusals included, carries the record ``id``.
    """
    return _guarded("set", ac_id, field, value, unaccepted)


def add_item(ac_id: str, field: str, item: Any, *, evidence: Any = None,
             wait_limit_seconds: float = 10.0, **unaccepted: Any) -> dict[str, Any]:
    """Add *item* to list *field* of the record with id *ac_id* (idempotent); return the answer mapping."""
    return _guarded("add", ac_id, field, item, unaccepted)


def _parse_args(argv: list[str]) -> tuple[str, dict[str, str], list[str]]:
    command = argv[0] if argv else ""
    options: dict[str, str] = {}
    unknown: list[str] = []
    rest = iter(argv[1:])
    for token in rest:
        name, eq, inline = token.partition("=")
        if name in _COMMANDS.get(command, ()):
            options[name] = inline if eq else next(rest, "")
        else:
            unknown.append(name)
    return command, options, unknown


def _command_answer(argv: list[str]) -> dict[str, Any]:
    command, options, unknown = _parse_args(argv)
    field = options.get("--field", "?")
    ac_id = options.get("--id")
    if command not in _COMMANDS:
        return _answer(ac_id, "refused_input_not_accepted", f"the command {command or '(none)'} is not accepted")
    if unknown:
        return _answer(ac_id, "refused_input_not_accepted",
                       f"the input {', '.join(unknown)} is not accepted (requested field {field})")
    payload_opt = "--value-json" if command == "set-field" else "--item-json"
    missing = [o for o in ("--id", "--field", payload_opt) if o not in options]
    if missing:
        return _answer(ac_id, "refused_input_not_accepted", f"missing input {', '.join(missing)}")
    try:
        payload = json.loads(options[payload_opt])
    except ValueError:
        return _answer(ac_id, "refused_input_not_accepted", f"the input {payload_opt} is not valid JSON")
    entry = set_field if command == "set-field" else add_item
    return entry(options["--id"], field, payload)


def main(argv: list[str] | None = None) -> int:
    """Run the command; print one JSON answer; return 0 for landed / already_set, else 1."""
    answer = _command_answer(list(sys.argv[1:] if argv is None else argv))
    try:
        print(json.dumps(answer, ensure_ascii=True))
    except (OSError, ValueError) as exc:
        logger.warning("ac_record: cannot print the answer: %s", exc)
        return 1
    return 0 if answer["outcome"] in _SUCCESS else 1


if __name__ == "__main__":
    sys.exit(main())
