"""
MODULE: kernel.graphs.answering.relaying
GOAL: Pass the person's answer on to a waiting run from an agent session (`relay`).
BUSINESS CONTEXT: DK-900f-1-v / ADR-085 Amendment 3. The person is away from the terminal and
    decided in the chat. The session only carries that decision, with the words that hold it.
    Those words are a record, not a proof.
ARCHITECTURE: Only what is special to passing on is checked here: the session, the words, their
    time, the gate's cancel and that a merge rests on new words. The answer itself takes the way of every other answer,
    operations.accept. The words are never logged.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
import json
import logging
from typing import Any

from pydantic import ValidationError

from kernel.contracts.interaction import HumanQuestion
from kernel.graphs import run_facts
from kernel.graphs.answering import operations
from kernel.graphs.run_control import Refusal
from kernel.persistence.relay import MAX_WORDS, RELAYED, Relay, SessionKind

logger = logging.getLogger(__name__)

_KEYS = {"answer", "words", "said_at"}
_CANCEL_CHOICE = "cancel"
_MERGE_CHOICE = "merge"
#: What a decoder puts where it could not read a character.
_REPLACED = "\ufffd"
_KINDS: dict[str, SessionKind] = {"CLAUDECODE": "claude_code", "CODEX_THREAD_ID": "codex"}


class _KeyTwice(ValueError):
    """A JSON object names one key twice, so it may hold a second answer."""


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Build a JSON object whose keys are all different."""
    made = dict(pairs)
    if len(made) != len(pairs):
        raise _KeyTwice
    return made


def _damaged() -> Refusal:
    """Return the refusal of a text that lost characters on its way here."""
    text = ("Nothing was recorded: the text on stdin is damaged; it is not UTF-8, or a character "
            "was replaced on the way. Write every character outside ASCII as a JSON escape, "
            "such as \\u00fc for \u00fc.")
    return Refusal("relay_text_damaged", text)


def _read(data: bytes) -> object:
    """Return the JSON value of a request, or None if it is none or names a key twice.

    Raises:
        Refusal: relay_text_damaged.
    """
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:  # only the type: the text may hold the words
        logger.warning("the request on stdin is no UTF-8: %s", type(exc).__name__)
        raise _damaged() from exc
    try:
        request = json.loads(text, object_pairs_hook=_once)
        damaged = _REPLACED in json.dumps(request, ensure_ascii=False)
    except (ValueError, RecursionError) as exc:
        logger.warning("cannot read the request on stdin: %s", type(exc).__name__)
        return None
    if damaged:
        raise _damaged()
    return request


def _session(environ: Mapping[str, str]) -> SessionKind:
    """Return the kind of agent session this command runs in.

    Raises:
        Refusal: not_an_agent_session.
    """
    for marker, kind in _KINDS.items():
        if environ.get(marker):
            return kind
    text = ("Only an agent session passes an answer on. At your own terminal use "
            "'leafcutter answer'.")
    raise Refusal("not_an_agent_session", text)


def _parts(request: object) -> dict[str, Any]:
    """Return the request if it holds one answer object and nothing unknown.

    Raises:
        Refusal: relay_invalid.
    """
    if (isinstance(request, dict) and set(request) <= _KEYS
            and isinstance(request.get("answer"), dict)):
        return request
    text = ('Nothing was recorded. Send one JSON object on stdin: {"answer": {"choice_id": ...} '
            'or {"free_text": ...}, "words": "...", "said_at": "..."}, for one answer only.')
    raise Refusal("relay_invalid", text)


def _said_at(value: object, now: datetime) -> datetime:
    """Return when the words were said, in UTC.

    Raises:
        Refusal: said_at_invalid.
    """
    try:
        said = datetime.fromisoformat(value) if isinstance(value, str) else None
        if said is not None and said.utcoffset() is not None:
            moment = said.astimezone(UTC)
            if moment <= now:
                return moment
    except (ValueError, OverflowError) as exc:
        logger.warning("said_at is no usable time: %s", type(exc).__name__)
    text = ("Nothing was recorded: said_at must say when the person said the words, as a past "
            "time with its offset, such as 2026-12-30T14:05:00+01:00.")
    raise Refusal("said_at_invalid", text)


def _relay(kind: SessionKind, parts: Mapping[str, Any], now: datetime) -> Relay:
    """Return the relay block of a request.

    Raises:
        Refusal: person_words_missing, said_at_invalid or relay_invalid.
    """
    words = parts.get("words")
    if not isinstance(words, str) or not words.strip():
        text = ("Nothing was recorded: words must hold what the person said, word for word. "
                "Without it an answer is not passed on.")
        raise Refusal("person_words_missing", text)
    said_at = _said_at(parts.get("said_at"), now)
    try:
        return Relay(passed_on_by=kind, words=words, said_at=said_at)
    except ValidationError as exc:
        logger.warning("the words cannot be recorded (%s problem)", exc.error_count())
        text = f"Nothing was recorded: words must be valid text of at most {MAX_WORDS} characters."
        raise Refusal("relay_invalid", text) from exc


def _refuse_cancel(answer: Mapping[str, Any]) -> None:
    """Refuse a gate's own cancel, which removes files.

    Raises:
        Refusal: cancel_not_relayed.
    """
    if str(answer.get("choice_id")).strip() == _CANCEL_CHOICE:
        text = ("Nothing was recorded: 'cancel' is not passed on. The person answers it at a "
                "terminal with 'leafcutter answer'.")
        raise Refusal("cancel_not_relayed", text)


def _require_new_words(ctx: operations.Context, run_id: str, interaction_id: str,
                       answer: Mapping[str, Any], said_at: datetime) -> None:
    """Refuse to merge on words said before this merge question was asked.

    A merge cannot be undone, and a merge question asked again asks about something new.

    Raises:
        Refusal: words_before_question.
    """
    if str(answer.get("choice_id")).strip() != _MERGE_CHOICE:
        return
    asked = operations.load_run(ctx.store, run_id).packets.get(interaction_id)
    if (not isinstance(asked, HumanQuestion) or said_at >= asked.created_at
            or _MERGE_CHOICE not in [choice.id for choice in asked.choices]):
        return
    asked_at = run_facts.iso(asked.created_at)
    text = (f"Nothing was recorded: the merge question was asked at {asked_at}, after these "
            "words were said. Ask the person now and pass on what they answer.")
    raise Refusal("words_before_question", text, asked_at=asked_at)


def relay(ctx: operations.Context, run_id: str, interaction_id: str, revision: int,
          data: bytes) -> dict[str, Any]:
    """Record the answer the person gave in a chat, as passed on, and continue the run with it.

    Args:
        ctx: The command's context.
        run_id: The waiting run.
        interaction_id: The one question answered.
        revision: The state revision the answer was written against.
        data: What stdin held: one JSON object {answer, words, said_at}.

    Returns:
        dict: What operations.accept returns.

    Raises:
        Refusal: With a code of this module or one of operations.accept; nothing is recorded.
    """
    kind = _session(ctx.environ)
    operations.require_open(ctx, run_id)
    parts = _parts(_read(data))
    _refuse_cancel(parts["answer"])
    passed_on = _relay(kind, parts, ctx.clock())
    _require_new_words(ctx, run_id, interaction_id, parts["answer"], passed_on.said_at)
    return operations.accept(
        ctx, run_id, interaction_id, revision, parts["answer"], RELAYED, passed_on)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: Damaged text is refused, and so is a merge on words older than
#   its question. (#DK-900f-1-v)
# - 2026-12-30 [python-coder]: relay, for a person who is away from the terminal. (#DK-900f-1-v)
# ====================================================================
