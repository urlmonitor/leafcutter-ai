"""
MODULE: _ac_record_answer
GOAL: The one place the AC-record writer builds, closes, prints and exit-codes its answer:
    exactly one strict-JSON ``ac_record.answer.v1`` mapping per invocation, naming an outcome
    from one closed set, with an exit status that agrees with the outcome.
BUSINESS CONTEXT: Every caller (agent steps, hooks, people) branches on the answer, so an
    outcome name outside the set, a second printed document, a traceback in place of an answer
    or an exit status that disagrees would each send a caller down the wrong path (ACS-1800c-2).
    A change to a top-level record must say plainly that it has no parent, distinct from a
    parent that cannot be determined (ACS-1800f-2).
ARCHITECTURE: ``OUTCOMES`` is the closed set (the reference document reads it from here).
    ``build`` always returns the same fifteen keys, JSON-safe, with no absolute path and no
    timestamp; an outcome outside the set is never passed on, it becomes ``internal_error``.
    ``from_exception`` turns an unexpected exception into that answer (type and message in the
    reason, one ERROR line on stderr, no traceback). ``emit`` writes the finished document in a
    single call to standard output and returns ``exit_status``. ``parent_object`` builds the
    ``parent`` part of a landed or already_set answer from the record as it will be
    (``PARENT_OUTCOMES`` is the fixed set of its outcome strings); ``stage_list`` names the files
    the commit step stages for a landed change. Used by ac_record.py for the module entry and
    the command entry alike.

DECISION HISTORY:
  - 2026-12-23 [python-coder/ACS-1800c-2]: Created. Outcomes the writer used before the closed
    set was fixed are mapped, not invented: ``refused_not_a_record`` answers as
    ``refused_unreadable_record``, ``failed_io`` as ``failed_write``, and
    ``refused_schema_unreadable`` as ``internal_error`` (an install fault, not a request fault).
    (#TICKETLESS reason=acs-1800e-ac-driven-no-ticket-file)
  - 2026-12-23 [python-coder/ACS-1800f-1,ACS-1800f-4]: ``parent_object`` names the parent record
    (derived by the store's one ``ac_parent_id.derive_parent_id``) and ``stage_list`` names the
    files to stage, only for a landed change; the writer itself never stages or edits the parent.
    (#TICKETLESS reason=acs-1800f-ac-driven-no-ticket-file)
  - 2026-12-28 [python-coder/ACS-1800f-2]: Added ``PARENT_OUTCOMES`` and ``parent_report``:
    ``top_level`` only for a level L0 record with no explicit parent; ``not_determinable`` for
    a non-L0 record with no explicit parent whose id yields no parent; ``None`` (parent stays
    null) for every other case, which ACS-1800f-1 owns. The parent object holds exactly
    outcome, id, path and reason. (#TICKETLESS reason=acs-1800f-ac-driven-no-ticket-file)
  - 2026-12-31 [python-coder/ACS-1800f-1-i,ACS-1800f-3]: ``parent_object`` lets an explicit ``parent``
    field on the record win over the id-derived parent (a missing explicit parent record is
    not_determinable naming the explicit id, never a fallback), and a bare id with no derivable parent
    that is not L0 states that the id yields no parent and the record does not declare itself top-level.
    (#TICKETLESS reason=acs-1800f-ac-driven-no-ticket-file)
  - 2026-12-31 [merge of origin/main]: ``parent_report`` (the interim ACS-1800f-2 subset, built in
    parallel on main) is folded into ``parent_object``, which now covers ``found`` and the explicit
    field. Kept from it: ``PARENT_OUTCOMES``, a ``top_level`` reason of null, and a
    ``not_determinable`` reason that is one sentence ending in a full stop.
    (#TICKETLESS reason=acs-1800f-ac-driven-no-ticket-file)
"""

# Criterion: ACS-1800f

from __future__ import annotations

import json
import logging
import sys
from typing import Any, Callable, TextIO

import ac_parent_id

logger = logging.getLogger(__name__)

SCHEMA = "ac_record.answer.v1"
OUTCOMES = frozenset({
    "landed", "already_set", "refused_input_not_accepted", "refused_unknown_id", "refused_duplicate_id",
    "refused_unknown_field", "refused_duplicate_key", "refused_unreadable_record", "refused_value_not_allowed",
    "refused_not_a_list", "refused_value_not_storable", "refused_candidate_check", "refused_changed_after_read",
    "refused_busy", "refused_no_authority", "refused_done_proof", "failed_write",
    "not_landed_read_back_mismatch", "internal_error",
})
SUCCESS = frozenset({"landed", "already_set"})
# Exit status of the outcomes that are neither success nor an ordinary refusal (2).
EXIT_STATUS = {"internal_error": 1, "refused_busy": 3, "failed_write": 4, "not_landed_read_back_mismatch": 5}
OPERATION = {"set": "set_field", "add": "add_item", "set-field": "set_field", "add-item": "add_item"}
_ALIASES = {
    "refused_not_a_record": "refused_unreadable_record",
    "failed_io": "failed_write",
    "refused_schema_unreadable": "internal_error",
}
# The answer parts a refusal or the writer may supply; anything else a refusal carries is dropped.
_PARTS = ("value_before", "value_after", "differing_fields", "allowed_values", "verdict", "parent", "stage")
# ACS-1800f-1/-2: the three fixed parent outcome strings, never collapsed.
PARENT_OUTCOMES = ("found", "top_level", "not_determinable")
_TOP_LEVEL_LEVEL = "L0"


def _parent_part(outcome: str, parent_id: str | None, path: str | None, reason: str | None) -> dict[str, Any]:
    """The parent part: exactly the keys outcome, id, path and reason."""
    return {"outcome": outcome, "id": parent_id, "path": path, "reason": reason}


def parent_object(ac_id: str, record: dict[str, Any],
                  find: Callable[[str], tuple[str | None, str]]) -> dict[str, Any]:
    """The ``parent`` part of an answer: {outcome, id, path, reason}, three outcomes never collapsed.

    The parent id is the record's explicit ``parent`` field when set (ACS-1800f-1-i), otherwise
    ``ac_parent_id.derive_parent_id``. ``found`` (that id's file located by *find*, which returns
    (store-relative path, reason)); ``top_level`` (an L0 record with no parent id; reason null);
    ``not_determinable`` (no parent id below L0, or the parent file cannot be located
    unambiguously; ``id`` then names the parent looked for). Reads only; the parent is never
    written, locked or staged here (ACS-1800f-1).
    """
    explicit = record.get("parent")
    explicit = explicit if isinstance(explicit, str) and explicit else None
    parent_id = explicit or ac_parent_id.derive_parent_id(ac_id)
    if parent_id is None:
        if record.get("level") == _TOP_LEVEL_LEVEL:
            return _parent_part("top_level", None, None, None)
        return _parent_part("not_determinable", None, None, (
            f"The parent of {ac_id} cannot be determined: the id {ac_id} yields no parent and "
            "the record does not declare itself top-level (L0)."))
    path, reason = find(parent_id)
    if path is None:
        # The id names the parent that was looked for and not located; a missing explicit parent
        # never falls back to the derived one (ACS-1800f-1-i, KI-ACS-20261025).
        return _parent_part("not_determinable", parent_id, None,
                            f"the explicit parent {explicit} has no record: {reason}" if explicit else reason)
    source = "its explicit parent field" if explicit else "its id"
    return _parent_part("found", parent_id, path, f"parent of {ac_id} taken from {source}")


def stage_list(store_root: str, record_path: str, parent: dict[str, Any]) -> list[str]:
    """Repository-relative files the commit step stages for a landed change: the record, then a found parent."""
    files = [f"{store_root}/{record_path}"]
    if parent.get("outcome") == "found":
        files.append(f"{store_root}/{parent['path']}")
    return files


def exit_status(outcome: str) -> int:
    """Exit status of an outcome: 0 success, 1 internal, 2 refused, 3 busy, 4 failed_write, 5 mismatch."""
    if outcome in SUCCESS:
        return 0
    return EXIT_STATUS.get(outcome, 2 if outcome.startswith("refused_") else 1)


def _closed(outcome: str, reason: str | None) -> tuple[str, str | None]:
    """Return the outcome and reason after mapping old names; an outcome outside the set is internal."""
    outcome = _ALIASES.get(outcome, outcome)
    if outcome in OUTCOMES:
        return outcome, reason
    logger.error("ac_record: the writer produced the outcome %r, which is not in the closed set", outcome)
    return "internal_error", f"the writer produced the outcome {outcome!r}, which is not in the closed set: {reason}"


def _json_safe(value: Any) -> Any:
    """Return *value* as strict JSON data: dates become text, a NaN or infinity becomes its repr."""
    try:
        return json.loads(json.dumps(value, default=str, allow_nan=False))
    except ValueError:
        return repr(value)


def build(mode: str | None, ac_id: Any, field: Any, outcome: str, reason: str | None = None,
          where: dict[str, str] | None = None, parts: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build the one ``ac_record.answer.v1`` mapping; every key is present, null or [] when it does not apply.

    *mode* is ``set`` / ``add`` (or the command name); *where* holds ``store_root`` and ``record_path``
    once known; *parts* holds the optional answer parts (values, differing fields, verdict, ...).
    """
    outcome, reason = _closed(outcome, reason)
    where = where or {}
    if outcome in SUCCESS:
        reason = None
    elif not reason:
        reason = outcome
    answer: dict[str, Any] = {
        "schema": SCHEMA, "outcome": outcome, "operation": OPERATION.get(mode or ""), "id": ac_id,
        "field": field, "store_root": where.get("store_root"), "record_path": where.get("record_path"),
        "value_before": None, "value_after": None, "reason": reason, "differing_fields": [],
        "allowed_values": None, "verdict": None, "parent": None, "stage": [],
    }
    answer.update({k: v for k, v in (parts or {}).items() if k in _PARTS})
    return _json_safe(answer)


def from_exception(mode: str | None, ac_id: Any, field: Any, exc: Exception,
                   where: dict[str, str] | None = None) -> dict[str, Any]:
    """The ``internal_error`` answer for an unexpected exception; logged at ERROR, never a traceback."""
    name = type(exc).__name__
    reason = f"{name}: {exc}" if str(exc) else name
    logger.error("ac_record: unexpected error changing %s.%s: %s", ac_id, field, reason)
    return build(mode, ac_id, field, "internal_error", reason, where)


def emit(answer: dict[str, Any], stream: TextIO | None = None) -> int:
    """Write the finished document in one call to standard output; return the exit status that agrees."""
    try:
        text = json.dumps(answer, ensure_ascii=True, allow_nan=False) + "\n"
        out = stream if stream is not None else sys.stdout
        out.write(text)
        out.flush()
    except (OSError, ValueError) as exc:
        logger.warning("ac_record: cannot print the answer: %s", exc)
        return 1
    return exit_status(answer["outcome"])
