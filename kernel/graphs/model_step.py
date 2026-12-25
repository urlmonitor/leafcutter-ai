"""
MODULE: kernel.graphs.model_step
GOAL: The one way a model step of a LangGraph route starts: build its starting context from
    named keys of the recorded run state, check it against the step's allowance, then run one
    fresh specialist through kernel.standalone_agent.graph_node.
BUSINESS CONTEXT: DK-900b-2 / DK-900b-2-i and ADR-084 sections 2.1-2.3 and 9. No earlier step's
    conversation reaches a later step, and a step over its allowance stops the run restartably
    instead of being trimmed to fit.
ARCHITECTURE: The context becomes the assignment's goal; nothing else of the state is sent.
    The check before the call uses kernel.standalone_agent.providers.count_context; its
    docstring says what an estimate does not cover (above all the role instructions and the
    files the role reads itself). The size recorded afterwards is the provider's own input
    total. The model tier is recorded, not applied. The returned ModelStepResult is the step
    record; it is not persisted here. graph_node is imported inside the call, so importing this
    module or kernel.graphs.runtime loads no LangGraph.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import json
import logging
from pathlib import Path
from typing import Any

from kernel.contracts.base import sha256_hex, utc_now
from kernel.contracts.capability import CapabilityResult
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
from kernel.standalone_agent.providers import count_context

__all__ = [
    "MissingStateKey", "ModelStep", "ModelStepResult", "ModelStepRunCancelled",
    "ModelStepStopped", "StepSettings", "load_step_settings", "run_model_step",
]

logger = logging.getLogger(__name__)

_ATTEMPTS = 5
_REMEDY = (
    "step {step}: the starting context measures {measured} tokens, over the step's allowance "
    "of {allowance}; raise allowance_tokens of step {step} to at least {measured} in the model "
    "step configuration, then resume the run"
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


def _assemble(step: ModelStep, state: Mapping[str, Any]) -> str:
    """Write each named key, in the step's order, into one text. Nothing else is read."""
    parts = []
    for key in step.state_keys:
        if key not in state:
            raise MissingStateKey(step.step_id, key)
        value = state[key]
        text = value if isinstance(value, str) else json.dumps(
            value, ensure_ascii=False, indent=2, sort_keys=True)
        parts.append(f"## {key}\n{text}")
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


def _sizes(result: CapabilityResult) -> dict[str, int | None]:
    """The provider-reported input total of the step and its three parts."""
    total = _total([usage.input_tokens for usage in result.usage])
    written = _total([usage.cache_write_tokens for usage in result.usage])
    read = _total([usage.cache_read_tokens for usage in result.usage])
    new = None if total is None or written is None or read is None else total - written - read
    return {"context_tokens": total, "new_input_tokens": new,
            "cache_write_tokens": written, "cache_read_tokens": read}


def run_model_step(
    step: ModelStep, state: Mapping[str, Any], *, settings: StepSettings,
    run_store: RunStorePort, run_id: str, workspace: Path, install_root: Path,
    output_dir: Path,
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

    Returns:
        ModelStepResult: What was sent, its sizes and the validated specialist result.

    Raises:
        MissingStateKey: If a named key is not recorded; nothing is written or started.
        ModelStepStopped: If the context is over the allowance; the model is not called.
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
    precall, provenance = count_context(
        settings.provider, context, overhead_tokens=settings.overhead_tokens)
    if precall > settings.allowance_tokens:
        raise _stop(step, settings, run_store, run_id, context, precall, attempt)
    if failure is not None:
        why = tables()["change_texts"]["running"]
        _write(run_store, run_id, lambda: {
            "status": RunStatus.RUNNING, "failure": None,
            "last_status_change": _changed(why)})

    from kernel.standalone_agent.graph_node import run_via_graph_node  # noqa: PLC0415  (lazy)

    invocation, result = run_via_graph_node(
        {**step.assignment, "goal": context}, workspace=workspace, install_root=install_root,
        output_dir=output_dir, provider=settings.provider)
    sizes = _sizes(result)
    total = sizes["context_tokens"]
    over = total is not None and total > settings.allowance_tokens
    if over:
        logger.warning(
            "Run %s step %s: the provider reports %s starting-context tokens, over the "
            "allowance of %s", run_id, step.step_id, total, settings.allowance_tokens)
    return ModelStepResult(
        step_id=step.step_id, role=str(step.assignment.get("role", "")), attempt=attempt,
        provider=settings.provider, model_tier=settings.model_tier, context=context,
        state_keys_read=step.state_keys, context_budget_tokens=settings.allowance_tokens,
        precall_tokens=precall, precall_provenance=provenance, over_allowance=over,
        invocation=invocation, result=result, **sizes,
    )


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 23:00 [python-coder]: New module. An over-allowance stop is handling M3 with
#   code context_allowance_exceeded; a cancelled run starts no step. (#DK-900b-2, #DK-900b-2-i)
# ====================================================================
