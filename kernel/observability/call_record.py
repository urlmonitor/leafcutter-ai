"""
MODULE: kernel.observability.call_record
GOAL: Exactly one step record for every model call that was launched, whatever happens to the
    process or the run store afterwards.
BUSINESS CONTEXT: DK-900c-1-i. A launched call is paid for. If the worker dies during it, or its
    result cannot be stored, the run must still show the step with unknown counts.
ARCHITECTURE: A record with outcome CALL_STARTED is written right before the launch and replaced
    in place by the finished or failed step. completed_step and record_step ask for other
    outcomes, so it is never taken for a finished step. A failed step carries its call on the
    exception, and the exception is marked so a route writes no second record.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging

from kernel.contracts.base import new_id
from kernel.contracts.capability import RequestedModel, Usage
from kernel.observability import run_usage
from kernel.persistence.base import RunStorePort, StepRun
from kernel.persistence.step_run import CALL_STARTED

__all__ = ["CallRecord", "already_recorded", "note_failed_call", "other_answers",
           "record_failed_call"]

logger = logging.getLogger(__name__)

_NO_RESULT = "no result of this call was stored: the process ended or the store failed"
_REASON_CHARS = 300
_CALL = "leafcutter_failed_call"
_RECORDED = "leafcutter_call_recorded"


@dataclass(frozen=True)
class _FailedCall:
    """A model call of a step that then failed, carried on the exception until recorded."""

    agent: str
    provider: str
    usage: tuple[Usage, ...]
    reason: str | None
    requested: RequestedModel | None
    answer: str | None = None
    refusal: str | None = None
    others: tuple[dict[str, str], ...] = ()


class CallRecord:
    """The one record of the call a model step is about to make."""

    def __init__(self, store: RunStorePort, run_id: str, node_id: str) -> None:
        """Name the step; nothing is written until the call is launched.

        Args:
            store: The run store.
            run_id: The run.
            node_id: The node that calls.
        """
        self.store, self.run_id, self.node_id = store, run_id, node_id
        self.step_id: str | None = None
        """Id of the record that waits for the result; None when no call is open."""

    def launching(
        self, agent: str, provider: str, requested: RequestedModel | None = None,
    ) -> None:
        """Write the record of a call that is about to be launched, with unknown counts.

        Args:
            agent: The role that runs the step.
            provider: Who serves the model.
            requested: The model asked for; None when none is.
        """
        if self.step_id is not None:
            return
        usage = [Usage(provider="host", calls=1)]
        served = run_usage.serving(agent, provider, usage, requested)
        step = StepRun(
            id=new_id("inv"), node_id=self.node_id, node_kind="model", outcome=CALL_STARTED,
            model_called=True, context_tokens=0, state_keys_read=[], usage=usage,
            served=served.model_copy(update={"unknown_reason": _NO_RESULT}))
        self.step_id = self.store.append_step_run(self.run_id, step).id

    def never_started(self) -> None:
        """Remove the record of a launch the operating system refused."""
        if self.step_id is not None:
            self.store.settle_step_run(self.run_id, self.step_id, None)
            self.step_id = None

    def settle(self, step: StepRun) -> StepRun:
        """Store the step, in the place of the open record when there is one.

        Args:
            step: The finished or failed step.

        Returns:
            StepRun: The stored record.
        """
        if self.step_id is None:
            return self.store.append_step_run(self.run_id, step)
        stored = self.store.settle_step_run(self.run_id, self.step_id, step)
        self.step_id = None
        return stored or step  # the store answers None only for a removal

    def keeps(self, exc: BaseException) -> None:
        """Say on an exception that the open record already stands for this call.

        Args:
            exc: What ends the step while its record is still open.
        """
        if self.step_id is not None:
            exc.__dict__[_RECORDED] = True


def _storable(text: str) -> str:
    """The text as the run store can write it: a lone surrogate becomes its \\udxxx escape."""
    return text.encode("utf-8", "backslashreplace").decode("utf-8")


def other_answers(others: tuple[dict[str, str], ...]) -> dict[str, list[dict[str, str]]]:
    """The part of a step's output that keeps the answers of its call that were not used.

    Args:
        others: Each answer as "answer", with "refused_because" when the provider refused it.

    Returns:
        dict: The key other_answers; empty when there are none.
    """
    kept = [{name: _storable(text) for name, text in other.items()} for other in others]
    return {"other_answers": kept} if kept else {}


def note_failed_call(
    exc: BaseException, *, agent: str, provider: str, started: bool, reported: Usage | None,
    requested: RequestedModel | None = None, answer: str | None = None,
    others: tuple[dict[str, str], ...] = (),
) -> None:
    """Keep on the exception what a failed step's call cost, if there was a call.

    Args:
        exc: What the step raised; it may carry the usage of the answer it refused.
        agent: The role that ran the step.
        provider: Who served the model.
        started: Whether the provider process was launched.
        reported: The usage the answer reported before it was refused.
        requested: The model the call asked for; None when it asked for none.
        answer: The answer text exactly as it came; None when the model gave none. Only a
            lone surrogate, which cannot be stored, is kept as its escape.
        others: The further answers of the same call, kept beside a refused one.
    """
    usage = list(getattr(exc, "usage", ())) or ([reported] if reported else [])
    if not usage and (started or answer is not None):
        usage = [Usage(provider="host", calls=1)]
    if not usage:
        return
    unknown = any(u.input_tokens is None or u.output_tokens is None for u in usage)
    reason = _storable(f"the call failed: {exc}")[:_REASON_CHARS] if unknown else None
    refusal = None
    if answer is not None:
        answer, refusal = _storable(answer), _storable(str(exc))
    exc.__dict__[_CALL] = _FailedCall(
        agent, provider, tuple(usage), reason, requested, answer, refusal, others)


def record_failed_call(record: CallRecord, exc: BaseException) -> None:
    """Record the failed model step whose call the exception carries; nothing without one.

    A refused answer is kept in the step's output with the reason; a step that failed
    without an answer keeps no output.

    Args:
        record: The step's call record.
        exc: What the step raised; it is marked, so the route writes no second record.
    """
    record.keeps(exc)
    call: _FailedCall | None = exc.__dict__.get(_CALL)
    if call is None:
        return
    step_id = new_id("inv")
    output = None if call.answer is None else {
        "refused_answer": call.answer, "refused_because": call.refusal,
        **other_answers(call.others)}
    record.settle(StepRun(
        id=step_id, node_id=record.node_id, node_kind="model", outcome="failed",
        model_called=True, context_tokens=0, state_keys_read=[], usage=list(call.usage),
        output=output,
        served=run_usage.served_by(
            record.run_id, step_id, agent=call.agent, provider=call.provider,
            usage=call.usage, reason=call.reason, requested=call.requested)))
    exc.__dict__[_RECORDED] = True


def already_recorded(exc: BaseException) -> bool:
    """Say whether the failure behind an exception already has its step record.

    Args:
        exc: The exception a route is about to record; its causes are looked at too.

    Returns:
        bool: True when a route must not write a second record.
    """
    pending, seen = [exc], set()
    while pending:
        current = pending.pop()
        if current.__dict__.get(_RECORDED):
            return True
        seen.add(id(current))
        pending.extend(e for e in (current.__cause__, current.__context__)
                       if e is not None and id(e) not in seen)
    return False


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: Every further answer of a call is kept as well. (#DK-900b-2-vi)
# - 2026-12-28 [python-coder]: A failed step keeps the refused answer and the reason as its
#   output; completed_step reads completed records only. (#DK-900b-2-iv)
# - 2026-12-28 [python-coder]: A lone surrogate is stored as its escape, so the storing error
#   no longer replaces the refusal. (#DK-900b-2-iv)
# - 2026-12-28 [python-coder]: A call's record says which model was asked for. (#DK-900b-2-ii) (#DK-900b-2-iii)
# - 2026-12-26 [python-coder]: New module. A record is opened before the launch, so a killed
#   worker or a failed write leaves the call visible as unknown. (#DK-900c-1-i)
# ====================================================================
