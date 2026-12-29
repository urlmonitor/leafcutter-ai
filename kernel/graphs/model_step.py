"""
MODULE: kernel.graphs.model_step
GOAL: The one way a model step of a LangGraph route starts: build its starting context from
    named keys of the recorded run state, then run one fresh specialist through
    kernel.standalone_agent.graph_node under the step's allowance.
BUSINESS CONTEXT: DK-900b-2 / DK-900b-2-i and ADR-084 sections 2.1-2.3 and 9. No earlier step's
    conversation reaches a later step, and a step over its allowance stops the run restartably
    instead of being trimmed to fit.
ARCHITECTURE: The context becomes the assignment's goal; nothing else of the state is sent.
    The allowance is checked where the prompt is complete (kernel.standalone_agent.providers),
    so role instructions and gathered evidence are counted; a refusal there becomes this
    module's restartable stop. The size recorded afterwards is the provider's own input
    total. The model the step's size stands for is asked of the provider
    (settings.requested). The specialist runs detached from the caller's graph, so no caller's checkpoint can answer for the model. The returned ModelStepResult is the step
    record; it is not persisted here. graph_node is imported inside the call, so importing this
    module or kernel.graphs.runtime loads no LangGraph. repeated_step builds the one repeat of a
    step whose answer was damaged JSON; the caller runs it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextvars import copy_context
from dataclasses import dataclass, replace
from functools import partial
import json
import logging
from pathlib import Path
from typing import Any, Literal

from kernel.contracts.base import sha256_hex, utc_now
from kernel.contracts.capability import CapabilityResult, Usage
from kernel.contracts.enums import RunStatus
from kernel.contracts.work import CapabilityInvocation
from kernel.graphs.model_step_settings import StepSettings, load_step_settings
from kernel.graphs.record_fields import tables
from kernel.persistence.base import (
    NodeFailure,
    RunRecord,
    RunRecordContended,
    RunStorePort,
    StatusChange,
)
from kernel.observability import call_record
from kernel.standalone_agent.ba.claude import DRAFTS_MARK
from kernel.standalone_agent.ba.claude_host import traced_call
from kernel.standalone_agent.ba.claude_usage import InputTokens
from kernel.standalone_agent.errors import ContextAllowanceExceeded, OutputRejectedError
from kernel.standalone_agent.providers import Allowance

__all__ = [
    "MissingStateKey", "ModelStep", "ModelStepResult", "ModelStepRunCancelled",
    "ModelStepStopped", "StepSettings", "load_step_settings", "repeated_step",
    "run_model_step",
]

logger = logging.getLogger(__name__)

_InputName = Literal["input_tokens", "cache_write_tokens", "cache_read_tokens"]
_ATTEMPTS = 5
_REMEDY = (
    "step {step}: the starting context (role instructions and evidence included) "
    "measures {measured} tokens, over the step's allowance "
    "of {allowance}; raise allowance_tokens of step {step} to at least {measured} in the model "
    "step configuration, then resume the run"
)
_REFUSED_KEY = "refused_answer"
_REFUSED_TEXT = (
    "The previous answer to this assignment could not be read as JSON. What was wrong: "
    "{detail}\n"
    "Give the complete answer again as valid JSON. Escape quotes, backslashes and line "
    "breaks inside file texts."
)


class MissingStateKey(LookupError):
    """The run has not recorded a state key the step names."""

    def __init__(self, step_id: str, key: str) -> None:
        """Build the message from the step and the key."""
        super().__init__(f"step {step_id} needs the state key '{key}', which is not recorded")


class ModelStepRunCancelled(RuntimeError):
    """The run is cancelled, so no model step starts on it."""

    def __init__(self, run_id: str) -> None:
        """Build the message from the run id."""
        super().__init__(f"run {run_id} is cancelled; no model step starts")


class ModelStepStopped(Exception):
    """The step stopped restartably before the model was called."""

    def __init__(self, failure: NodeFailure) -> None:
        """Keep the recorded failure and its sizes."""
        super().__init__(f"model step stopped: {failure.remedy}")
        self.failure = failure
        self.allowance_tokens = failure.allowance_tokens
        self.measured_tokens = failure.measured_tokens


@dataclass(frozen=True)
class ModelStep:
    """A model step of a route: the state keys it may see and its role's fixed assignment."""

    step_id: str
    state_keys: tuple[str, ...]
    assignment: Mapping[str, Any]


@dataclass(frozen=True)
class ModelStepResult:
    """The record of one model step that ran.

    A token count is None when the provider did not report it; it is never guessed as 0.
    """

    step_id: str
    role: str
    attempt: int
    provider: str
    model_tier: str
    context: str
    state_keys_read: tuple[str, ...]
    context_budget_tokens: int
    precall_tokens: int
    precall_provenance: str
    context_tokens: int | None
    new_input_tokens: int | None
    cache_write_tokens: int | None
    cache_read_tokens: int | None
    over_allowance: bool
    invocation: CapabilityInvocation
    result: CapabilityResult
    unknown_reason: str | None = None
    """Which usage figures the answer left out, when it left out only some."""
    other_answers: tuple[dict[str, str], ...] = ()
    """The answers of the call that were not used."""


def repeated_step(
    step: ModelStep, state: Mapping[str, Any], exc: BaseException,
) -> tuple[ModelStep, dict[str, Any]] | None:
    """Return the step and state of the one repeat after a refused, damaged JSON answer.

    Only an exact OutputRejectedError that says what was wrong with an answer holding a JSON
    object is repeated, and not a step that already names the key refused_answer. The damaged
    answer itself is not sent; the recorded state of the run is not changed (the state is a
    copy). The new key stands before "proposals", which sets everything behind it apart as data.

    Args:
        step: The step whose call was refused.
        state: The run's recorded state.
        exc: What the step raised.

    Returns:
        tuple: The step with one further state key and the state copy holding it; None when
            the step is not to be asked again.
    """
    detail = getattr(exc, "damaged_json", None)
    if type(exc) is not OutputRejectedError or not detail or _REFUSED_KEY in step.state_keys:
        return None
    keys = list(step.state_keys)
    keys.insert(keys.index("proposals") if "proposals" in keys else len(keys), _REFUSED_KEY)
    return (replace(step, state_keys=tuple(keys)),
            {**state, _REFUSED_KEY: _REFUSED_TEXT.format(detail=detail)})


def _inert(text: str) -> str:
    """A value that cannot open a section: its "## " lines are indented, the drafts mark goes."""
    return "".join(f" {line}" if line.startswith("## ") else line
                   for line in text.replace(DRAFTS_MARK, "").splitlines(keepends=True))


def _assemble(step: ModelStep, state: Mapping[str, Any]) -> str:
    """Write each named key, in the step's order, into one text. Nothing else is read."""
    parts = []
    for key in step.state_keys:
        if key not in state:
            raise MissingStateKey(step.step_id, key)
        value = state[key]
        text = value if isinstance(value, str) else json.dumps(
            value, ensure_ascii=False, indent=2, sort_keys=True)
        mark = DRAFTS_MARK if key == "proposals" and isinstance(value, str) else ""
        parts.append(f"## {key}\n{mark}{_inert(text)}")
    return "\n\n".join(parts)


def _open_record(run_store: RunStorePort, run_id: str) -> RunRecord:
    """Load the run record, refusing a cancelled run."""
    record = run_store.get_run(run_id)
    if record.cancel is not None or record.status is RunStatus.CANCELLED:
        raise ModelStepRunCancelled(run_id)
    return record


def _write(
    run_store: RunStorePort, run_id: str, change: Callable[[], dict[str, Any]],
) -> None:
    """Apply `change` to the run record unless someone else changes it at the same time."""
    for _ in range(_ATTEMPTS):
        record = _open_record(run_store, run_id)
        updated = record.model_copy(update={**change(), "updated_at": utc_now()})
        if run_store.compare_and_update(updated, record.state_revision):
            return
    raise RunRecordContended(run_id)


def _changed(why: str) -> StatusChange:
    """The runner's last status change."""
    return StatusChange(by="runner", channel=None, at=utc_now(), why=why)


def _stop(
    step: ModelStep, settings: StepSettings, run_store: RunStorePort, run_id: str,
    context: str, measured: int, attempt: int,
) -> ModelStepStopped:
    """Record the restartable stop on the run and return the exception to raise."""
    allowance = settings.allowance_tokens
    failure = NodeFailure(
        node=step.step_id, kind="limit_exceeded", code="context_allowance_exceeded",
        attempt=attempt, input_fingerprint=f"sha256:{sha256_hex(context)}", handling="M3",
        restartable=True, provider=settings.provider, allowance_tokens=allowance,
        measured_tokens=measured,
        remedy=_REMEDY.format(step=step.step_id, measured=measured, allowance=allowance),
    )
    why = tables()["change_texts"]["step_over_allowance"].format(step=step.step_id)
    _write(run_store, run_id, lambda: {
        "status": RunStatus.FAILED, "failure": failure, "last_status_change": _changed(why)})
    logger.warning("Run %s: %s", run_id, failure.remedy)
    return ModelStepStopped(failure)


def _total(values: list[int | None]) -> int | None:
    """Sum the reported counts; None as soon as one call did not report it."""
    reported = [value for value in values if value is not None]
    return sum(reported) if values and len(reported) == len(values) else None


def _own(usage: Usage, name: str) -> int | None:
    """One count of the model that did the step's work: further models are not its context."""
    count = getattr(usage, name)
    if count is None:
        return None
    return count - sum(getattr(other, name) or 0 for other in usage.other_models or [])


def _sizes(result: CapabilityResult, largest: InputTokens | None) -> dict[str, int | None]:
    """The provider-reported input total of the step and its three parts.

    Of a call that made several requests it is the largest one's: the usage adds them up, but
    each request sent the context again.
    """
    names: tuple[_InputName, ...] = ("input_tokens", "cache_write_tokens", "cache_read_tokens")
    total, written, read = (
        largest[name] if largest else _total([_own(usage, name) for usage in result.usage])
        for name in names)
    new = None if total is None or written is None or read is None else total - written - read
    return {"context_tokens": total, "new_input_tokens": new,
            "cache_write_tokens": written, "cache_read_tokens": read}


def _run_detached(assignment: dict[str, Any], **parameters: Any) -> tuple[Any, Any]:
    """Run the specialist's one-node graph outside the caller's graph, if there is one.

    Called from a route graph, the specialist graph would otherwise join the route's
    checkpoint and answer a step run again from there, without calling the model. Only
    LangGraph's own context is cleared; every other context variable is kept.
    """
    from langchain_core.runnables.config import var_child_runnable_config  # noqa: PLC0415

    from kernel.standalone_agent.graph_node import run_via_graph_node  # noqa: PLC0415  (lazy)

    def run() -> tuple[Any, Any]:
        var_child_runnable_config.set(None)
        return run_via_graph_node(assignment, **parameters)

    return copy_context().run(run)


def run_model_step(
    step: ModelStep, state: Mapping[str, Any], *, settings: StepSettings,
    run_store: RunStorePort, run_id: str, workspace: Path, install_root: Path,
    output_dir: Path, call: call_record.CallRecord | None = None,
) -> ModelStepResult:
    """Run one model step of a route from the recorded run state.

    Running the step again after an allowance stop is its next attempt; it measures the
    context again and, when it now fits, takes the recorded failure off the run.

    Args:
        step: The step: its id, the state keys it may read and its role's assignment.
        state: The run's recorded state.
        settings: The step's configured allowance, provider, tier and overhead.
        run_store: The store holding the run.
        run_id: The run the step belongs to.
        workspace: The consumer workspace the specialist is confined to.
        install_root: The deployed install root.
        output_dir: Where the specialist may write its proposals.
        call: The record to open before a model call is launched; None records none.

    Returns:
        ModelStepResult: What was sent, its sizes and the validated specialist result.

    Raises:
        MissingStateKey: If a named key is not recorded; nothing is written or started.
        ModelStepStopped: If the complete prompt is over the allowance; the model is not
            called and no usage is recorded.
        ModelStepRunCancelled: If the run is cancelled.
        ProviderUnavailableError: If the configured provider cannot run.
        AdmissionError: If the assignment is refused.
        OutputRejectedError: If the specialist's output is refused.
    """
    context = _assemble(step, state)
    failure = _open_record(run_store, run_id).failure
    if failure is not None and failure.node != step.step_id:
        failure = None
    attempt = failure.attempt + 1 if failure else 1
    if failure is not None:
        why = tables()["change_texts"]["running"]
        _write(run_store, run_id, lambda: {
            "status": RunStatus.RUNNING, "failure": None,
            "last_status_change": _changed(why)})

    role = str(step.assignment.get("role", ""))
    call = call or call_record.CallRecord(run_store, run_id, step.step_id)
    with traced_call(
            partial(call.launching, role, settings.provider, settings.requested),
            call.never_started) as trace:
        try:
            invocation, result = _run_detached(
                {**step.assignment, "goal": context}, workspace=workspace,
                install_root=install_root, output_dir=output_dir, provider=settings.provider,
                model=settings.requested, allowance=Allowance(settings.allowance_tokens, settings.overhead_tokens))
        except ContextAllowanceExceeded as exc:
            logger.warning("Run %s step %s: %s", run_id, step.step_id, exc)
            raise _stop(
                step, settings, run_store, run_id, context, exc.measured_tokens,
                attempt) from exc
        except Exception as exc:
            logger.warning("Run %s step %s failed: %s", run_id, step.step_id, exc)
            call_record.note_failed_call(
                exc, agent=role, provider=settings.provider, started=trace.started,
                reported=trace.usage, requested=settings.requested, answer=trace.answer,
                others=trace.others)
            raise
    sizes = _sizes(result, trace.largest)
    total = sizes["context_tokens"]
    over = total is not None and total > settings.allowance_tokens
    if over:
        logger.warning(
            "Run %s step %s: the provider reports %s starting-context tokens, over the "
            "allowance of %s", run_id, step.step_id, total, settings.allowance_tokens)
    return ModelStepResult(
        step_id=step.step_id, role=role, attempt=attempt,
        provider=settings.provider, model_tier=settings.model_tier, context=context,
        state_keys_read=step.state_keys, context_budget_tokens=settings.allowance_tokens,
        precall_tokens=result.diagnostics["precall_tokens"],
        precall_provenance=result.diagnostics["precall_provenance"], over_allowance=over,
        invocation=invocation, result=result, unknown_reason=trace.unreported,
        other_answers=trace.others, **sizes,
    )


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: The context of a call with several requests is its largest
#   request. (#DK-900b-2-vi)
# - 2026-12-28 [python-coder]: repeated_step() builds the one repeat of a step whose answer was
#   damaged JSON: one further state key, refused_answer, on a copy of the state. (#DK-900b-2-v)
# - 2026-12-28 [python-coder]: A failed step hands the answer it got to its failed-call record.
#   (#DK-900b-2-iv)
# - 2026-12-28 [python-coder]: The step asks for the model of its size. (#DK-900b-2-ii) (#DK-900b-2-iii)
# - 2026-12-27 [python-coder]: No value of a state key can open a section. (#DK-900d-3)
# - 2026-12-26 [python-coder]: The call is recorded before it is launched; the context size is
#   the working model's. (#DK-900c-1-i)
# - 2026-12-26 [python-coder]: A live reply without usage does not stop the step, and a step
#   that fails after its call started keeps that on the exception for the run's record.
#   (#DK-900c-1-i)
# - 2026-12-24 23:00 [python-coder]: New module. An over-allowance stop is handling M3 with
#   code context_allowance_exceeded; a cancelled run starts no step. (#DK-900b-2, #DK-900b-2-i)
# - 2026-12-25 [python-coder]: The allowance is checked on the complete prompt inside the
#   specialist run, not on the assembled context here: real steps started at 102,540 and
#   134,222 tokens against 40,000. (#DK-900b-2-i)
# - 2026-12-25 [python-coder]: The specialist runs detached from the caller's graph context: under
#   a checkpointed route a step run again replayed the old answer. (#DK-900b-2)
# ====================================================================
