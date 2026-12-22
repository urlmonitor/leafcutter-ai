"""
MODULE: _ac_record_authority
GOAL: Decide whether a change to a protected field of an AC record carries the authority
    it needs: the protected-field list, the signed grant, and its one verification.
BUSINESS CONTEXT: Requirement wording and approvals decide what the work is and whether it
    may start; a caller's bare claim is never authority (ACS-1800d, ACS-400b, ADR-085).
ARCHITECTURE: ``load_protected_fields`` reads config/ac_record_protected_fields.json from
    the writer's own install location (never from a request input or environment variable)
    and fails closed. ``authorize`` is called by ac_record with the value the record will
    hold; it raises ``Refusal`` unless the evidence is a signed grant: HMAC-SHA256 over the
    canonical serialisation, keyed by the per-install answer key. ``answer_key_path``,
    ``sign_grant``, ``utc_now`` and ``protected_content_hash`` are the one definition every
    issuer and test imports. The key location comes from the operating system's account
    database (POSIX) or known-folder API (Windows), never HOME or any request input.
    The done_proof kind is a proof, not an authority: ``authorize`` leaves it to ACS-1800e.

DECISION HISTORY:
  - 2026-12-22 [python-coder/ACS-1800d]: Created with ACS-1800d-1..4.
    (#TICKETLESS reason=acs-1800d-ac-driven-no-ticket-file)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import sys
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, NoReturn

from _ac_record_text import Refusal, same

logger = logging.getLogger(__name__)

LIST_REL = ("config", "ac_record_protected_fields.json")
LIST_NAME = "ac_record_protected_fields"
LIST_SCHEMA = "ac_record.protected_fields.v1"
ROLE_KIND, PERSON_KIND, DONE_KIND = "requirement_defining_role", "person_approval", "done_proof"
_REQUIRES = (ROLE_KIND, PERSON_KIND, DONE_KIND)
_GRANT_KIND = {ROLE_KIND: "requirement_defining", PERSON_KIND: "person_approval"}
_ROLES = ("product-owner", "business-analyst", "it-po", "person")
_CHANNELS = {ROLE_KIND: ("atlas", "terminal", "graph_stage"), PERSON_KIND: ("atlas", "terminal")}
_MAX_LIFETIME = timedelta(hours=24)
_GRANT_MEMBERS = ("kind", "record_id", "field", "role", "channel", "run_id", "content_sha256",
                  "issued_at", "expires_at", "proof")


def _list_path() -> Path:
    return Path(__file__).resolve().parent.parent.parent.joinpath(*LIST_REL)


def _list_failure(why: str) -> NoReturn:
    """Fail closed: every request answers internal_error naming the list."""
    message = f"the protected-field list {LIST_NAME}.json is unusable: {why}"
    raise Refusal("internal_error", message)


def _check_entry(entry: Any) -> dict[str, Any]:
    if not isinstance(entry, dict) or not isinstance(entry.get("field"), str):
        _list_failure("an entry has no field name")
    values = entry.get("values")
    if values != "any" and not isinstance(values, list):
        _list_failure(f"the entry for {entry['field']} has no valid values")
    if entry.get("requires") not in _REQUIRES:
        _list_failure(f"the entry for {entry['field']} has an unknown requires kind")
    return entry


def load_protected_fields() -> list[dict[str, Any]]:
    """Return the entries of the install's own protected-field list; Refusal(internal_error) when unusable."""
    path = _list_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("ac_record: cannot read the protected-field list %s: %s", path, exc)
        _list_failure(f"cannot be read ({exc})")
    if not isinstance(data, dict) or data.get("schema") != LIST_SCHEMA or not isinstance(data.get("protected"), list):
        _list_failure(f"it is not a {LIST_SCHEMA} document")
    if not data["protected"]:
        _list_failure("it protects no field, which would turn every check off")
    return [_check_entry(entry) for entry in data["protected"]]


def answer_key_path() -> Path:
    """Where the per-install answer key is; taken from the account database / known folder only."""
    if sys.platform == "win32":
        return _windows_config_dir() / "leafcutter" / "answer.key"
    import os
    import pwd  # POSIX only

    return Path(pwd.getpwuid(os.getuid()).pw_dir) / ".config" / "leafcutter" / "answer.key"


def _windows_config_dir() -> Path:
    """The roaming AppData known folder, from the platform API (not APPDATA)."""
    if sys.platform != "win32":
        message = "the known-folder API exists only on Windows"
        raise OSError(message)
    import ctypes
    import uuid
    from ctypes import wintypes

    roaming = uuid.UUID("3EB685DB-65F9-4CF6-A03A-E3EF65729F3D")
    guid = (ctypes.c_byte * 16).from_buffer_copy(roaming.bytes_le)
    buffer = ctypes.c_wchar_p()
    code = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, wintypes.HANDLE(0), ctypes.byref(buffer))
    if code != 0 or not buffer.value:
        message = "the known-folder API did not return the user config directory"
        raise OSError(message)
    return Path(buffer.value)


def load_answer_key() -> bytes:
    """Read the answer key at ``answer_key_path()``; Refusal(refused_no_authority) when absent or unreadable."""
    path = answer_key_path()
    try:
        key = path.read_bytes()
    except OSError as exc:
        logger.warning("ac_record: cannot read the answer key %s: %s", path, exc)
        key = b""
    if not key:
        reason = "no person-channel key on this install"
        raise Refusal("refused_no_authority", reason)
    return key


def utc_now() -> datetime:
    """The current instant, timezone-aware (replaceable by a test)."""
    return datetime.now(timezone.utc)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str).encode("utf-8")


def sign_grant(payload: Mapping[str, str], key: bytes) -> str:
    """Return the HMAC-SHA256 proof over the canonical serialisation of every member except ``proof``."""
    body = {k: v for k, v in payload.items() if k != "proof"}
    return hmac.new(key, _canonical(body), hashlib.sha256).hexdigest()


def protected_content_hash(record: Mapping[str, Any]) -> str:
    """SHA-256 of the canonical JSON of the record's requirement-defining field values."""
    fields = sorted(e["field"] for e in load_protected_fields() if e["requires"] == ROLE_KIND)
    return hashlib.sha256(_canonical({f: record.get(f) for f in fields})).hexdigest()


def _needs(entry: dict[str, Any], field: str, value: Any) -> str:
    """The sentence naming what the entry requires for this change."""
    if entry["requires"] == ROLE_KIND:
        return f"changing {field} needs the authority of a requirement-defining role"
    if entry["requires"] == PERSON_KIND:
        return f"setting {field} to {value!r} needs a person's approval"
    return f"setting {field} to {value!r} needs a passing done proof"


def _refuse(entry: dict[str, Any], field: str, value: Any, why: str) -> Refusal:
    return Refusal("refused_no_authority", f"{_needs(entry, field, value)} ({entry['requires']}): {why}")


def _instant(text: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo is not None else None


def _grant_problem(grant: Any, entry: dict[str, Any], expect: dict[str, Any], record: Mapping[str, Any]) -> str:
    """Name the first condition the grant fails, or '' when it holds (the grant is never echoed)."""
    if not isinstance(grant, dict) or any(not isinstance(grant.get(m), str) for m in _GRANT_MEMBERS):
        return "the evidence is not a signed grant"
    body = {k: v for k, v in grant.items() if k != "proof"}
    # Compare bytes: compare_digest raises TypeError on non-ASCII str.
    proof = grant["proof"].encode("utf-8")
    if not hmac.compare_digest(proof, sign_grant(body, load_answer_key()).encode("ascii")):
        return "the grant proof does not match"
    wrong = [k for k, v in expect.items() if not same(grant.get(k), v)]
    if wrong:
        return f"the grant does not match the request in {', '.join(sorted(wrong))}"
    if grant["role"] not in _ROLES or grant["channel"] not in _CHANNELS[entry["requires"]]:
        return "the grant role or channel is not accepted for this change"
    issued, expires = _instant(grant["issued_at"]), _instant(grant["expires_at"])
    now = utc_now()
    if issued is None or expires is None or not issued <= now <= expires or expires - issued > _MAX_LIFETIME:
        return "the grant is not valid now or its lifetime is over 24 hours"
    if grant["content_sha256"] != protected_content_hash(record):
        return "the grant was issued for different requirement content"
    return ""


def _expectation(entry: dict[str, Any], ac_id: str, field: str, value: Any) -> dict[str, Any]:
    expect = {"kind": _GRANT_KIND[entry["requires"]], "record_id": ac_id, "field": field}
    if entry["requires"] == PERSON_KIND:
        expect.update(value=value, role="person")
    return expect


def _gated(entry: dict[str, Any], field: str, value: Any) -> bool:
    if entry["field"] != field:
        return False
    return entry["values"] == "any" or any(same(value, v) for v in entry["values"])


def authorize(ac_id: str, field: str, value: Any, record: Mapping[str, Any], evidence: Any,
              entries: list[dict[str, Any]]) -> None:
    """Raise Refusal(refused_no_authority) unless *evidence* carries the authority every gating entry needs."""
    for entry in (e for e in entries if _gated(e, field, value) and e["requires"] != DONE_KIND):
        # done_proof entries are a proof, not an authority: ACS-1800e consumes that entry.
        if evidence is None:
            raise _refuse(entry, field, value, "no evidence was given")
        problem = _grant_problem(evidence, entry, _expectation(entry, ac_id, field, value), record)
        if problem:
            raise _refuse(entry, field, value, problem)
