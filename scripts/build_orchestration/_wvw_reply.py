"""
MODULE: scripts/build_orchestration/_wvw_reply.py
GOAL: Read the preparer's raw reply and sort its entries against the owed names.
BUSINESS CONTEXT: TQ-500g-1-ix, contract TQ-500g-1-iv. The reply never defines what is
    owed and its claims (diff, caught, test names, anomalies) are never trusted: only the
    status, reason and replacements of an entry whose name matches an owed name EXACTLY
    are used. A reply that cannot be read stops the step; a malformed entry inside a
    readable reply only fails that one name. TQ-500g-1-xxi: text before the one JSON object
    (a platform warning line) is kept word for word as a notice and never interpreted; a
    second whole object stops the step, and a cut-off object is never searched for an
    inner one.
ARCHITECTURE: Pure functions over text and dicts (no I/O). :class:`ReplyError` carries
    the full error sentence the step prints.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

UNREADABLE = "the preparer's reply could not be read"
STATUSES = ("prepared", "could_not_prepare")
NO_ANSWER = "no alteration returned"
TWO_ANSWERS = "more than one alteration returned"
NO_REASON = "no reason given"
TWO_OBJECTS = "two answers were found"


class ReplyError(Exception):
    """The reply stops the step; ``str(exc)`` is the error the step prints."""

    notice: str | None = None  # the text that stood before the object, set by parse_reply


@dataclass
class Reply:
    """A readable success-shape reply: its entries and its anomalies (log only)."""

    entries: list = field(default_factory=list)
    anomalies: list[str] = field(default_factory=list)
    notice: str | None = None


@dataclass
class Answer:
    """What the reply says for one owed name: a refusal reason, or replacements to apply."""

    reason: str = ""
    replacements: list[dict] = field(default_factory=list)


def _unreadable(detail: str) -> ReplyError:
    """Build the unreadable-reply error."""
    msg = f"{UNREADABLE}: {detail}"
    return ReplyError(msg)


def _notice(head: str) -> str | None:
    """Return *head* word for word without the blank lines around it, or None when it is blank."""
    return re.sub(r"\A(?:[ \t]*\r?\n)+", "", head).rstrip() or None


def _holds_object(text: str, pos: int) -> bool:
    """Return True when a whole JSON object starts anywhere in *text* at or after *pos*."""
    decoder = json.JSONDecoder()
    start = text.find("{", pos)
    while start >= 0:
        try:
            decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            start = text.find("{", start + 1)
        else:
            return True
    return False


def _no_object(text: str) -> ReplyError:
    """Build the error of a reply that has no ``{``, or whose first one stands inside a list."""
    try:
        json.loads(text)
    except (ValueError, RecursionError) as exc:
        return _unreadable(f"not one usable JSON value ({exc})")
    return _unreadable("not one JSON object")


def _one_object(text: str, start: int) -> dict:
    """Decode the object opening at *start*; nothing but blank text may follow it.

    Only the first ``{`` is ever tried: an object inside a cut-off one is not the answer.
    """
    try:
        data, end = json.JSONDecoder().raw_decode(text, start)
        json.dumps(data, ensure_ascii=False).encode("utf-8")  # a lone surrogate cannot be written back
    except (ValueError, RecursionError) as exc:  # UnicodeEncodeError is a ValueError
        raise _unreadable(f"not one usable JSON value ({exc})") from exc
    rest = text[end:].lstrip()
    if not rest:
        return data
    if _holds_object(text, end):
        raise _unreadable(TWO_OBJECTS)
    extra = json.JSONDecodeError("Extra data", text, len(text) - len(rest))
    raise _unreadable(f"not one usable JSON value ({extra})")


def _read_answer(data: dict, work_key: str) -> Reply:
    """Check the shape of the decoded object; return the success-shape :class:`Reply`."""
    anomalies = data.get("anomalies", [])
    if not isinstance(anomalies, list) or not all(isinstance(a, str) for a in anomalies):
        raise _unreadable("anomalies is not a list of strings")
    if data.get("status") == "failed":
        summary = data.get("blocker_summary")
        if not isinstance(summary, str):
            raise _unreadable("the failed shape has no blocker_summary")
        msg = f"the preparer reported failure: {summary}"
        raise ReplyError(msg)
    if not isinstance(data.get("work_key"), str) or not isinstance(data.get("entries"), list):
        raise _unreadable("it matches neither the success nor the failed shape")
    if data["work_key"] != work_key:
        raise _unreadable(f"it is for work key {data['work_key']!r}, not {work_key!r}")
    return Reply(data["entries"], anomalies)


def parse_reply(text: str, work_key: str) -> Reply:
    """Parse *text* as the preparer's reply for *work_key*.

    Args:
        text: The raw reply text: one JSON object, with or without text before it.
        work_key: The work key the step was started for.

    Returns:
        The :class:`Reply`; ``notice`` is the text before the object, or None.

    Raises:
        ReplyError: When the reply is unreadable, holds two objects or is the failed
            shape. ``notice`` on the error is the text before the first ``{``.
    """
    if not text.strip():
        raise _unreadable("the reply is empty")
    start = text.find("{")
    notice = _notice(text if start < 0 else text[:start])
    try:
        if start < 0 or text[:start].rstrip().endswith("["):  # an object inside a list is not the answer
            raise _no_object(text)
        reply = _read_answer(_one_object(text, start), work_key)
    except ReplyError as exc:
        exc.notice = notice
        raise
    reply.notice = notice
    return reply


def group_by_name(entries: list, owed: list[str]) -> tuple[dict[str, list[dict]], list[str]]:
    """Group reply entries by owed name (exact match); return ``(groups, ignored names)``."""
    groups: dict[str, list[dict]] = {name: [] for name in owed}
    ignored: list[str] = []
    for item in entries:
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(name, str):
            continue
        if name in groups:
            groups[name].append(item)
        elif name not in ignored:
            ignored.append(name)
    return groups, ignored


def _one_line(reason: object) -> str:
    """Return *reason* on one line, or the fixed wording when there is none."""
    if not isinstance(reason, str) or not reason.strip():
        return NO_REASON
    return re.sub(r"\r\n|\r|\n", " ", reason)


def _bad_replacement_field(repls: object) -> str:
    """Return the name of the first malformed replacement field, or ``""`` when all are fine."""
    if not isinstance(repls, list) or not repls:
        return "replacements"
    for repl in repls:
        if not isinstance(repl, dict):
            return "replacements"
        for key in ("path", "old", "new"):
            if not isinstance(repl.get(key), str):
                return key
    return ""


def answer_for(answers: list[dict]) -> Answer:
    """Turn the reply entries for one owed name into an :class:`Answer`."""
    if not answers:
        return Answer(NO_ANSWER)
    if len(answers) > 1:
        return Answer(TWO_ANSWERS)
    item = answers[0]
    status = item.get("status")
    if status not in STATUSES:
        return Answer("malformed reply entry: status")
    if status == "could_not_prepare":
        return Answer(_one_line(item.get("reason")))
    bad = _bad_replacement_field(item.get("replacements"))
    if bad:
        return Answer(f"malformed reply entry: {bad}")
    return Answer(replacements=item["replacements"])


# DECISION HISTORY
# ================================================================================
# - 2026-12-24 00:55 [python-coder]: Only the object at the first brace is ever decoded, so a cut-off reply is never searched for an inner object; text before it is kept as a notice. (#TICKETLESS reason=fast-lane-build-TQ-500g-1-xxi)
