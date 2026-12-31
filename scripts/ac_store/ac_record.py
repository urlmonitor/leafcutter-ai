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
  - 2026-12-22 [python-coder/ACS-1800b]: File operations, the per-record lock and the
    atomic swap moved to _ac_record_guard.py; the change is now made under the lock,
    checked before the swap, read back after it, and answers ``already_set``,
    ``refused_busy``, ``refused_changed_after_read``, ``failed_write``,
    ``refused_unreadable_record`` and ``refused_value_not_allowed``; exit statuses
    follow ACS-1800c-2. ``wait_limit_seconds`` / ``--wait-limit`` now take effect.
    (#TICKETLESS reason=acs-1800b-ac-driven-no-ticket-file)
  - 2026-12-22 [python-coder/ACS-1800b]: Review gaps: lock directory is per-user and
    independent of temp-dir settings; ``add_item`` compares loaded values with their
    types (``same``); one ``_wait_acceptable`` rule refuses a NaN, infinite or negative
    wait limit for the CLI and the Python API alike.
    (#TICKETLESS reason=acs-1800b-ac-driven-no-ticket-file)
  - 2026-12-22 [python-coder/ACS-1800c]: The read-back compares the whole record with the
    change the writer made and answers ``not_landed_read_back_mismatch`` with the values
    read from disk (``value_before`` / ``value_after``) and ``differing_fields``, leaving
    the file as found (no rollback), all under the lock; an unreadable record named for
    the id answers ``refused_unreadable_record`` naming the cause.
    (#TICKETLESS reason=acs-1800c-ac-driven-no-ticket-file)
  - 2026-12-23 [python-coder/ACS-1800c-2]: Every answer is the ``ac_record.answer.v1`` mapping
    built by _ac_record_answer.py (closed outcome set, fifteen keys, exit status, one write to
    stdout); an unexpected exception becomes ``internal_error`` in both entries. [ACS-1800c-3]:
    ``main`` only parses and prints; the authority and done gates stay in ``_change_locked``,
    shared by ``set_field`` / ``add_item`` and the command; every writer module is deployed.
    (#TICKETLESS reason=acs-1800e-ac-driven-no-ticket-file)
  - 2026-12-28 [python-coder/ACS-1800f-2]: A landed answer now carries ``parent`` from
    ``answers.parent_report`` for the record as changed: ``top_level`` for a level L0 record
    with no explicit parent, ``not_determinable`` for a non-L0 record with no explicit parent
    whose id yields no parent through the deployed sibling ``ac_parent_id.derive_parent_id``
    (read only, rule not copied); every other case keeps ``parent`` null until ACS-1800f-1.
    (#TICKETLESS reason=acs-1800f-ac-driven-no-ticket-file)
  - 2026-12-31 [ACS-1800f-1, f-1-i, f-4]: ``parent_report`` is replaced by
    ``answers.parent_object`` (explicit parent field first, else ``derive_parent_id``; adds
    ``found``), taken from the record as it will be, after the authority check, for
    ``already_set`` and ``landed`` alike; a landed answer also carries ``stage`` from
    ``answers.stage_list``. The writer still stages nothing.
    (#TICKETLESS reason=acs-1800f-ac-driven-no-ticket-file)
"""

# Criterion: ACS-1800f

from __future__ import annotations

import json
import logging
import math
import sys
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

import yaml

import _ac_record_answer as answers
import _ac_record_authority as authority
import _ac_record_done as done
import _ac_record_guard as guard
from _ac_record_text import (
    Refusal,
    append_item as _text_append_item,
    check_candidate,
    load_mapping,
    load_record,
    record_id,
    replace_field as _text_replace_field,
    same as _same,
    storable,
)

logger = logging.getLogger(__name__)

_STORE_PARTS = ("docs", "acceptance-criteria")
_SCHEMA_REL = ("config", "ac_store_schema.json")
_OPTION = {
    "id": "--id", "field": "--field", "value": "--value-json", "item": "--item-json",
    "evidence": "--evidence-json", "wait_limit": "--wait-limit",
}
# The one declaration of the request inputs the writer accepts; the command parser's options
# below and the module signatures (``evidence``, ``wait_limit_seconds``) follow it (ACS-1800d-4).
REQUEST_INPUTS = tuple(_OPTION)
# Every environment variable the writer's own modules read (the lock directory); none of them
# can unlock a protected field or move the store.
ENV_VARS_READ = guard.ENV_VARS_READ
# The locale / temp-dir / Windows system variables the oracle child inherits (done module allowlist).
ORACLE_CHILD_ENV_PASSTHROUGH = done.ENV_VARS_READ
_COMMANDS = {
    "set-field": tuple(o for n, o in _OPTION.items() if n != "item"),
    "add-item": tuple(o for n, o in _OPTION.items() if n != "value"),
}
_exit_status = answers.exit_status  # the one exit-status rule lives in _ac_record_answer
_DEFAULT_WAIT = 10.0
_MAX_WAIT = 60.0


def _find_store(start: Path) -> Path | None:
    for base in (start, *start.parents):
        candidate = base.joinpath(*_STORE_PARTS)
        if candidate.is_dir():
            return candidate
    return None


def _schema_properties() -> dict[str, Any]:
    schema = Path(__file__).resolve().parent.parent.parent.joinpath(*_SCHEMA_REL)
    try:
        data = json.loads(schema.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("ac_record: cannot read the store schema %s: %s", schema, exc)
        raise Refusal("refused_schema_unreadable", f"the store schema {schema} cannot be read") from exc
    return data.get("properties", {})


def _probe(path: Path, ac_id: str) -> tuple[bool, str]:
    """Return (carries the id, the load problem of a file named for the id that does not load)."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        logger.warning("ac_record: cannot read %s: %s", path, exc)
        return False, str(exc) if path.stem == ac_id else ""
    if path.stem != ac_id and ac_id.encode("utf-8") not in raw:
        return False, ""
    try:
        return record_id(load_mapping(raw.decode("utf-8"))) == ac_id, ""
    except (UnicodeDecodeError, yaml.YAMLError, Refusal) as exc:
        logger.warning("ac_record: unreadable record %s: %s", path, exc)
        return False, str(exc) if path.stem == ac_id else ""


def _locate(store: Path, ac_id: str) -> Path:
    hits: list[Path] = []
    broken: list[tuple[Path, str]] = []
    for path in sorted(p for p in store.rglob("*.yaml") if p.is_file()):
        hit, problem = _probe(path, ac_id)
        if hit:
            hits.append(path)
        elif problem:
            broken.append((path, problem))
    if not hits and broken:
        path, problem = broken[0]
        raise Refusal("refused_unreadable_record",
                      f"the record {path.relative_to(store).as_posix()} does not load: {problem}")
    if not hits:
        raise Refusal("refused_unknown_id", f"no record carries the id {ac_id}")
    if len(hits) > 1:
        names = ", ".join(p.relative_to(store).as_posix() for p in hits)
        raise Refusal("refused_duplicate_id", f"the id {ac_id} is carried by more than one file: {names}")
    return hits[0]


def _find_parent(store: Path, parent_id: str) -> tuple[str | None, str]:
    """Locate the parent's file by loaded id (read only, no lock); (store-relative path, reason)."""
    try:
        return _locate(store, parent_id).relative_to(store).as_posix(), ""
    except Refusal as refusal:
        return None, f"{refusal.outcome}: {refusal.reason}"


def _enum_of(prop: dict[str, Any]) -> list[Any] | None:
    """The enum the schema states for a property, directly or in one of its oneOf branches."""
    if "enum" in prop:
        return prop["enum"]
    return next((b["enum"] for b in prop.get("oneOf", []) if "enum" in b), None)


def _allows_null(prop: dict[str, Any]) -> bool:
    return any(b.get("type") == "null" for b in prop.get("oneOf", []))


def _check_request(field: str, payload: Any) -> None:
    properties = _schema_properties()
    if field not in properties:
        raise Refusal("refused_unknown_field", f"{field} is not a field of the AC store schema")
    if not storable(payload):
        raise Refusal("refused_value_not_storable", f"the value for {field} cannot be written as UTF-8 text")
    enum = _enum_of(properties[field])
    if payload is None and _allows_null(properties[field]):
        return
    if enum is not None and not any(_same(payload, allowed) for allowed in enum):
        raise Refusal("refused_value_not_allowed", f"{payload!r} is not an allowed value of {field}",
                      allowed_values=enum)


def _loaded_mapping(text: str) -> yaml.MappingNode:
    try:
        return load_mapping(text)
    except yaml.YAMLError as exc:
        raise Refusal("refused_unreadable_record", f"the record does not load: {exc}") from exc


def _loaded_record(text: str) -> dict[str, Any]:
    """Load the record text before the swap; a value that cannot be constructed is an unreadable record."""
    try:
        return load_record(text)
    except yaml.YAMLError as exc:
        raise Refusal("refused_unreadable_record", f"the record does not load: {exc}") from exc


def _build(mode: str, old_text: str, field: str, payload: Any) -> tuple[str | None, Any, Any]:
    """Return (candidate text, or None when already set; value before; expected value after)."""
    mapping = _loaded_mapping(old_text)
    loaded = _loaded_record(old_text)
    before = loaded.get(field)
    if mode == "add":
        return _text_append_item(old_text, mapping, field, payload), before, [*(before or []), payload]
    if field in loaded and _same(before, payload):
        return None, before, payload
    return _text_replace_field(old_text, mapping, field, payload), before, payload


def _candidate_text(candidate: bytes) -> str:
    hook = guard.CANDIDATE_HOOK
    if hook is not None:
        candidate = hook(candidate)
    try:
        return candidate.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Refusal("refused_candidate_check",
                      f"the changed record did not read back as UTF-8 text: {exc}") from exc


def _differing_fields(disk: dict[str, Any], expected: dict[str, Any]) -> list[str]:
    """Names of the fields whose value on disk is not the one the change should have left."""
    names = [*expected, *(k for k in disk if k not in expected)]
    return [n for n in names if n not in disk or n not in expected or not _same(disk[n], expected[n])]


def _read_back(path: Path, field: str, before: Any, expected_record: dict[str, Any]) -> Any:
    """Read the record fresh from disk (lock held); return the target value or raise the mismatch.

    The answer carries the values actually read (``value_before`` / ``value_after``), never the
    requested one; nothing is rolled back.
    """
    try:
        loaded = load_record(guard.read_record_bytes(path).decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        logger.warning("ac_record: cannot read back %s: %s", path, exc)
        raise Refusal("not_landed_read_back_mismatch",
                      f"the record was replaced but could not be read back: {exc}; the file was left as found",
                      value_before=before, value_after=None, differing_fields=[field]) from exc
    disk = loaded if isinstance(loaded, dict) else {}
    differing = _differing_fields(disk, expected_record)
    if differing:
        raise Refusal("not_landed_read_back_mismatch",
                      f"the record on disk differs in {', '.join(differing)} from the change written "
                      f"(fields other than {field} count too); the file was left as found",
                      value_before=before, value_after=disk.get(field), differing_fields=differing)
    return disk.get(field)


@dataclass(frozen=True)
class _Request:
    """One accepted change request: what to change, the evidence offered and the protected list."""

    mode: str
    ac_id: str
    field: str
    payload: Any
    evidence: Any
    protected: list[dict[str, Any]]
    where: dict[str, str]


def _verdict_before_lock(req: _Request, path: Path, store: Path) -> done.Gate | None:
    """Obtain the done verdict, before the lock, for a request whose candidate LOADS work_status done.

    Keyed on the loaded candidate, never the request text. Anything the locked path answers
    itself (unloadable record, refused request) is left to it.
    """
    try:
        old_text = guard.read_record_bytes(path).decode("utf-8")
        new_text = _build(req.mode, old_text, req.field, req.payload)[0]
        if new_text is None or not done.needs_verdict(load_record(old_text), load_record(new_text)):
            return None
    except (Refusal, UnicodeDecodeError, yaml.YAMLError) as exc:
        logger.warning("ac_record: no done verdict sought for %s; the locked path answers: %s", req.ac_id, exc)
        return None
    return done.prepare(req.ac_id, path, store)


def _gate_under_lock(gate: done.Gate | None, path: Path, store: Path) -> None:
    if gate is not None:
        done.recheck(gate, path, store)


def _require_gate(gate: done.Gate | None, old_text: str, new_text: str | None) -> None:
    """A done candidate with no verdict held (the record changed since the first read) is refused."""
    if new_text is not None and gate is None and done.needs_verdict(_loaded_record(old_text), _loaded_record(new_text)):
        raise Refusal("refused_changed_after_read",
                      "the record changed after it was read and now needs a done verdict; nothing was written")


def _change_locked(req: _Request, path: Path, store: Path, gate: done.Gate | None = None) -> dict[str, Any]:
    mode, ac_id, field = req.mode, req.ac_id, req.field
    original = guard.read_record_bytes(path)
    guard.at_stage(guard.STAGE_AFTER_READ, path)
    _gate_under_lock(gate, path, store)
    old_text = original.decode("utf-8")
    new_text, before, expected = _build(mode, old_text, field, req.payload)
    _require_gate(gate, old_text, new_text)
    # The authority check runs on the value the record will hold, for a replaced and for an
    # inserted key alike, before anything is written (ACS-1800d).
    authority.authorize(ac_id, field, expected, _loaded_record(old_text), req.evidence, req.protected)
    expected_record = {**_loaded_record(old_text), field: expected}
    # ACS-1800f: the parent of the record as it will be (read only; never written, locked or staged).
    parent = answers.parent_object(ac_id, expected_record, partial(_find_parent, store))
    if new_text is None:
        return answers.build(mode, ac_id, field, "already_set", where=req.where,
                             parts={"value_before": before, "value_after": before, "parent": parent})
    candidate = _candidate_text(new_text.encode("utf-8"))
    check_candidate(old_text, candidate, field, expected)
    guard.swap_in(path, original, candidate.encode("utf-8"))
    guard.at_stage(guard.STAGE_AFTER_SWAP, path)
    after = _read_back(path, field, before, expected_record)
    return answers.build(mode, ac_id, field, "landed", where=req.where, parts={
        "value_before": before, "value_after": after, "verdict": gate.verdict if gate is not None else None,
        "parent": parent, "stage": answers.stage_list(req.where["store_root"], req.where["record_path"], parent)})


def _edit(req: _Request, wait: float) -> dict[str, Any]:
    _check_request(req.field, req.payload)
    store = _find_store(Path.cwd())
    if store is None:
        raise Refusal("refused_unknown_id", "no docs/acceptance-criteria store at or above the working directory")
    req.where["store_root"] = store.relative_to(store.parents[1]).as_posix()
    path = _locate(store, req.ac_id)
    req.where["record_path"] = path.relative_to(store).as_posix()
    gate = _verdict_before_lock(req, path, store)
    with guard.record_lock(path, wait):
        guard.remove_stale_copies(path)
        return _change_locked(req, path, store, gate)


def _wait_acceptable(value: Any) -> bool:
    """The one wait-limit rule for the CLI and the API: a finite number of seconds, never negative."""
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value >= 0)


def _guarded(mode: str, ac_id: str, field: str, payload: Any, unaccepted: dict[str, Any],
             wait: float, evidence: Any = None) -> dict[str, Any]:
    refuse = partial(answers.build, mode, ac_id, field, "refused_input_not_accepted")
    if not _wait_acceptable(wait):
        return refuse(f"the wait limit {wait!r} is not accepted; it must be a number of seconds from 0")
    if unaccepted:
        return refuse(f"the input {', '.join(sorted(unaccepted))} is not accepted (requested field {field})")
    where: dict[str, str] = {}
    try:
        req = _Request(mode, ac_id, field, payload, evidence, authority.load_protected_fields(), where)
        return _edit(req, wait)
    except Refusal as refusal:
        return answers.build(mode, ac_id, field, refusal.outcome, refusal.reason, where, refusal.extra)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        logger.warning("ac_record: change of %s.%s failed: %s", ac_id, field, exc)
        return answers.build(mode, ac_id, field, "failed_write", f"the change could not be made: {exc}", where)
    except Exception as exc:  # noqa: BLE001 - no exception reaches a caller; every outcome is an answer
        return answers.from_exception(mode, ac_id, field, exc, where)


def set_field(ac_id: str, field: str, value: Any, *, evidence: Any = None,
              wait_limit_seconds: float = 10.0, **unaccepted: Any) -> dict[str, Any]:
    """Set top-level *field* of the record with id *ac_id* to *value*; return the answer mapping.

    Preservation guarantee: the record file is changed byte-exact outside the changed
    value. Every other byte survives untouched: key order, comments, quoting and other
    formatting, blank lines and each line ending (CRLF or LF), so the diff is only the
    lines of the changed field. The result is re-parsed and verified before the swap.
    Every answer, refusals included, carries the record ``id``.
    """
    return _guarded("set", ac_id, field, value, unaccepted, wait_limit_seconds, evidence)


def add_item(ac_id: str, field: str, item: Any, *, evidence: Any = None,
             wait_limit_seconds: float = 10.0, **unaccepted: Any) -> dict[str, Any]:
    """Add *item* to list *field* of the record with id *ac_id* (idempotent); return the answer mapping."""
    return _guarded("add", ac_id, field, item, unaccepted, wait_limit_seconds, evidence)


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
    field = options.get("--field")
    ac_id = options.get("--id")
    refuse = partial(answers.build, command, ac_id, field, "refused_input_not_accepted")
    if command not in _COMMANDS:
        return refuse(f"the command {command or '(none)'} is not accepted")
    if unknown:
        return refuse(f"the input {', '.join(unknown)} is not accepted (requested field {field or '?'})")
    payload_opt = "--value-json" if command == "set-field" else "--item-json"
    missing = [o for o in ("--id", "--field", payload_opt) if o not in options]
    if missing:
        return refuse(f"missing input {', '.join(missing)}")
    try:
        payload = json.loads(options[payload_opt])
    except ValueError:
        return refuse(f"the input {payload_opt} is not valid JSON")
    wait = _wait_limit(options.get("--wait-limit"))
    if wait is None:
        return refuse(f"the input --wait-limit must be a number of seconds from 0 to {_MAX_WAIT:g}")
    evidence = None
    if "--evidence-json" in options:
        try:
            evidence = json.loads(options["--evidence-json"])
        except ValueError:
            return refuse(f"the input --evidence-json is not valid JSON (requested field {field})")
    entry = set_field if command == "set-field" else add_item
    return entry(options["--id"], options["--field"], payload, evidence=evidence, wait_limit_seconds=wait)


def _wait_limit(text: str | None) -> float | None:
    """Parse --wait-limit; the default when absent, None when not a number in 0..60."""
    if text is None:
        return _DEFAULT_WAIT
    try:
        value = float(text)
    except ValueError:
        return None
    return value if _wait_acceptable(value) and value <= _MAX_WAIT else None


def main(argv: list[str] | None = None) -> int:
    """Run the command; print one JSON answer; return the exit status that agrees with its outcome."""
    try:
        answer = _command_answer(list(sys.argv[1:] if argv is None else argv))
    except Exception as exc:  # noqa: BLE001 - an unexpected error is an internal_error answer, not a traceback
        answer = answers.from_exception(None, None, None, exc)
    return answers.emit(answer)


if __name__ == "__main__":
    sys.exit(main())
