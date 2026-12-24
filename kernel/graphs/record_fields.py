"""
MODULE: kernel.graphs.record_fields
GOAL: The rules for what a run record says about a run: its name, its run kind, why it failed
    and who changed its state last.
BUSINESS CONTEXT: DK-900e-2-iv. A person must see what each decision run is about and why it
    stopped; the kernel service records it and the run list derives it for runs recorded earlier.
ARCHITECTURE: Pure rules over plain values, shared by the writer (kernel.service) and the reader
    (kernel.graphs.run_facts). Codes, recognised beginnings and words are data in
    run_states.json. Loads no LangGraph.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from kernel.contracts import schema_ids
from kernel.contracts.enums import ActorKind, RunStatus
from kernel.contracts.interaction import HostWorkRequest, HumanQuestion
from kernel.contracts.run import RunEvent
from kernel.persistence.base import Channel, EndReason, RunRecord, StatusChange

Packet = HostWorkRequest | HumanQuestion

DECISION = "decision"
_NAME_LENGTH = 100
_STATES_FILE = Path(__file__).with_name("run_states.json")
_FAILED = frozenset({RunStatus.PARTIAL, RunStatus.BLOCKED, RunStatus.FAILED})
_WAITING = frozenset({RunStatus.WAITING_HUMAN, RunStatus.WAITING_HOST})


@lru_cache(maxsize=1)
def tables() -> dict[str, Any]:
    """Return the data of run_states.json (read once per process).

    Raises:
        OSError: If the file cannot be read.
    """
    return json.loads(_STATES_FILE.read_text(encoding="utf-8"))


def run_name(request: str) -> str | None:
    """Return the first non-empty line of a request, cut after 100 characters."""
    line = next((text.strip() for text in request.splitlines() if text.strip()), None)
    if line is None or len(line) <= _NAME_LENGTH:
        return line
    return line[:_NAME_LENGTH] + "..."


def work_words(operation: str) -> dict[str, str]:
    """Return the words for work asked of the agent session: in a line and as a heading."""
    words = tables()["work"].get(operation)
    if words is not None:
        return words
    text = operation.replace("_", " ")
    return {"text": text, "title": text[:1].upper() + text[1:]}


def first_line(text: str) -> str:
    """Return the first non-empty line of a text, stripped."""
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def _from_diagnostics(diagnostics: Sequence[str]) -> EndReason | None:
    """Return the reason a diagnostic names (a stop at the recursion limit)."""
    for marker, code in tables()["end_reasons"]["diagnostics"].items():
        found = next((text for text in diagnostics if marker in text), None)
        if found is not None:
            return EndReason(code=code, text=found)
    return None


def _from_partial(limitations: Sequence[str]) -> EndReason | None:
    """Return the cause of a partial ending: its last limitation with a known beginning."""
    for prefix, code in tables()["end_reasons"]["partial_limitations"].items():
        for text in reversed(limitations):
            if text.startswith(prefix):
                return EndReason(code=code, text=text.removeprefix(prefix).strip())
    return None


def _from_blocked(limitations: Sequence[str], events: Sequence[RunEvent]) -> EndReason | None:
    """Return the code of a recorded work_item.blocked event with the limitation naming it."""
    for event in reversed(events):
        if event.kind != "work_item.blocked":
            continue
        code = event.detail.split(":", 1)[0]
        prefix = f"{code}:"
        for text in reversed(limitations):
            if code and text.startswith(prefix):
                return EndReason(code=code, text=text.removeprefix(prefix).strip())
    return None


def _from_ending(status: RunStatus, limitations: Sequence[str],
                 events: Sequence[RunEvent]) -> EndReason | None:
    """Return the cause that belongs to the way the run ended (partial or blocked)."""
    if status is RunStatus.PARTIAL:
        return _from_partial(limitations)
    if status is RunStatus.BLOCKED:
        return _from_blocked(limitations, events)
    return None


def _from_error(errors: Sequence[dict[str, Any]]) -> EndReason | None:
    """Return the first recorded error as the reason."""
    if not errors:
        return None
    return EndReason(code=errors[0].get("code"),
                     text=errors[0].get("message") or str(errors[0]))


def end_reason(status: RunStatus, outcome: Any, diagnostics: Sequence[str],
               events: Sequence[RunEvent]) -> EndReason | None:
    """Return why a run failed, from what was recorded about it.

    Args:
        status: The stored run status.
        outcome: The run outcome (a RunOutcome, the "outcome" object of report.json, or None).
        diagnostics: Diagnostics of the service besides the outcome's own.
        events: The recorded events of the run.

    Returns:
        EndReason | None: None unless the run ended partial, blocked or failed.
    """
    if status not in _FAILED:
        return None
    if outcome is not None and not isinstance(outcome, dict):
        outcome = outcome.model_dump(mode="json")
    recorded = outcome or {}
    limitations = recorded.get("limitations") or []
    reason = _from_diagnostics([*diagnostics, *(recorded.get("diagnostics") or [])])
    reason = reason or _from_ending(status, limitations, events)
    reason = reason or _from_error(recorded.get("errors") or [])
    return reason or EndReason(code=None, text=tables()["end_reasons"]["none_recorded"])


def started_change(at: datetime) -> StatusChange:
    """Return the change that creating a run is."""
    return StatusChange(by="runner", channel=None, at=at,
                        why=tables()["change_texts"]["started"])


def cancel_change(channel: Channel | None, at: datetime, actor: ActorKind) -> StatusChange:
    """Return the change a cancel is; only a human actor is the person."""
    texts = tables()["change_texts"]
    if actor is not ActorKind.HUMAN:
        return StatusChange(by="runner", channel=channel, at=at, why=texts["cancelled_by_session"])
    return StatusChange(by="person", channel=channel, at=at, why=texts["cancelled_by_person"])


def _asked(packet: Packet) -> str:
    """Return why a run waits: the question asked or the work asked for."""
    texts = tables()["change_texts"]
    if isinstance(packet, HumanQuestion):
        return texts["question"].format(question=first_line(packet.question))
    return texts["work"].format(work=work_words(packet.operation)["text"])


def _finished(outcome: Any) -> str:
    """Return why a run completed, with the number of proposals its report holds."""
    texts = tables()["change_texts"]
    output = getattr(outcome, "output", None)
    proposals: list[Any] = []
    if output is not None and output.schema_id == schema_ids.OPTIONS:
        proposals = output.payload.get("options") or []
    if not proposals:
        return texts["finished"]
    key = "proposal" if len(proposals) == 1 else "proposals"
    why = texts[key].format(count=len(proposals))
    return why + texts["in_report"] if outcome.report_ref else why


def _why(record: RunRecord, outcome: Any) -> str:
    """Return why a run has the state the record now says, for a change the runner made."""
    if record.end_reason is not None:
        return record.end_reason.text
    if record.status is RunStatus.COMPLETED:
        return _finished(outcome)
    return tables()["change_texts"].get(record.status.value, record.status.value)


def runner_change(current: RunRecord, record: RunRecord, packet: Packet | None, outcome: Any,
                  events: Sequence[RunEvent]) -> StatusChange | None:
    """Return the last change to write with `record`, which replaces `current`.

    A wait is dated by what was asked, so writing it again changes nothing. Any other state that
    the stored record already has keeps what is recorded, unknown included.

    Args:
        current: The stored record.
        record: The record about to be written, end reason included.
        packet: The interaction the run now waits on, if any.
        outcome: The run outcome, if the run produced one.
        events: The recorded events of the run.

    Returns:
        StatusChange | None: The change, or None while it is unknown.
    """
    if record.status in _WAITING and packet is not None:
        return StatusChange(by="runner", channel=None, at=packet.created_at, why=_asked(packet))
    if record.status is current.status:
        return current.last_status_change
    finished = [event.at for event in events if event.kind == "run.finished"]
    return StatusChange(by="runner", channel=None, why=_why(record, outcome),
                        at=finished[-1] if finished else record.updated_at)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder]: The rules for the last status change. (#BO-4600g-2)
# - 2026-12-24 [python-coder]: One rule for the name and the end reason, used by the service
#   that writes the record and by the reader of older records. (#DK-900e-2-iv)
# ====================================================================
