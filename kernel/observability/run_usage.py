"""
MODULE: kernel.observability.run_usage
GOAL: One usage record per model step of a run, and a run's per-step breakdown whose totals are
    the sum of its live records.
BUSINESS CONTEXT: DK-900c-1, -1-i, -2, -2-i. An unknown figure stays unknown (None) and is never
    shown or summed as 0; scripted practice usage is never counted as live.
ARCHITECTURE: A record is a view of a step run: the counts stay in StepRun.usage and
    StepRun.served adds what they do not say, so no figure is stored twice and no total is stored
    at all. Reads run-store files only, through the port; loads no LangGraph. A record's
    input_tokens is new input only, while Usage.input_tokens is the total with both cache parts.
"""

from __future__ import annotations

from collections.abc import Sequence
import logging
from typing import Any, Literal

from kernel.contracts.capability import RequestedModel, Usage
from kernel.persistence.base import RunStorePort, StepRun, StepServed

__all__ = [
    "UNKNOWN_REASON", "breakdown", "comparison", "live_summary", "read_records",
    "record_usage", "served_by", "serving", "unknown_steps",
]

logger = logging.getLogger(__name__)

UNKNOWN_REASON = "provider response carried no usage"
_COUNTS = ("input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens")
_FIELDS = (*_COUNTS, "total_tokens")
_OFFLINE = "offline-scripted"
_ASKED = ("tier", "model", "effort")


def _unreported(usage: Usage) -> bool:
    """Say whether a call did not report what it read or wrote."""
    return usage.input_tokens is None or usage.output_tokens is None


def serving(
    agent: str, provider: str | None, usage: Sequence[Usage],
    requested: RequestedModel | None = None,
) -> StepServed:
    """Derive kind, source and unknown reason from who served a step's call.

    Args:
        agent: The role that ran the step.
        provider: Who served the model ('claude' or 'scripted'); None when not recorded.
        usage: The step's StepRun.usage.
        requested: The model the call asked for; None when it asked for none.

    Returns:
        StepServed: What a step run records about its call.
    """
    kind: Literal["live", "offline-scripted"] = "live"
    source: Literal["provider-response", "scripted-fixture"] = "provider-response"
    if provider == "scripted":
        kind, source = "offline-scripted", "scripted-fixture"
    return StepServed(
        agent=agent, provider=provider, usage_kind=kind, source=source, requested=requested,
        unknown_reason=UNKNOWN_REASON if any(map(_unreported, usage)) else None)


def served_by(
    run_id: str, step_id: str, *, agent: str, provider: str, usage: Sequence[Usage],
    reason: str | None = None, requested: RequestedModel | None = None,
) -> StepServed | None:
    """Return what a step run records about its model call, warning when usage is unknown.

    Args:
        run_id: The run.
        step_id: The step run's id.
        agent: The role that ran the step.
        provider: Who served the model ('claude' or 'scripted').
        usage: The step's StepRun.usage.
        reason: Why counts are unknown, when more is known than that there were none.
        requested: The model the call asked for; None when it asked for none.

    Returns:
        StepServed | None: None for a step with no usage, which gets no record.
    """
    if not usage:
        return None
    served = serving(agent, provider, usage, requested)
    if served.unknown_reason:
        if reason:
            served = served.model_copy(update={"unknown_reason": reason})
        logger.warning("Run %s step %s: usage is unknown: %s",
                       run_id, step_id, served.unknown_reason)
    return served


def record_usage(
    store: RunStorePort, run_id: str, step_id: str, *, agent: str, provider: str,
    usage: Sequence[Usage],
) -> None:
    """Make the usage record of a stored step run; the first write wins.

    Args:
        store: The run store.
        run_id: The run.
        step_id: The step run.
        agent: The role that ran the step.
        provider: Who served the model ('claude' or 'scripted').
        usage: The step's StepRun.usage; empty (a code step) records nothing.

    Raises:
        LookupError: If the run has no such step run.
        ValueError: If `usage` is not what the step run holds.
    """
    if not usage:
        return
    step = next((s for s in store.read_step_runs(run_id) if s.id == step_id), None)
    if step is not None and step.served is not None:
        return
    if step is not None and list(usage) != step.usage:
        msg = f"step {step_id} of run {run_id} holds a different usage"
        raise ValueError(msg)
    served = served_by(run_id, step_id, agent=agent, provider=provider, usage=usage)
    if served is not None:  # always, for a non-empty usage
        store.annotate_step_run(run_id, step_id, served)


def _served(step: StepRun) -> StepServed:
    """Return the step's serving record; an older step run has none, so say only what it shows."""
    if step.served is not None:
        return step.served
    scripted = all(u.provider == "native" and u.model_id == "scripted-offline"
                   for u in step.usage)
    return serving("", "scripted" if scripted else None, step.usage)


def _count(usage: Usage, name: str, offline: bool) -> int | None:
    """One count of one call; input_tokens as new input only. None is unknown."""
    if name.startswith("cache_"):
        value = getattr(usage, name)
        return 0 if value is None and offline else value
    if name == "output_tokens" or usage.input_tokens is None:
        return getattr(usage, name)
    write = _count(usage, "cache_write_tokens", offline)
    read = _count(usage, "cache_read_tokens", offline)
    return None if write is None or read is None else usage.input_tokens - write - read


def _sum(values: Sequence[int | None]) -> int | None:
    """Sum the values; None as soon as one is unknown."""
    known = [value for value in values if value is not None]
    return sum(known) if len(known) == len(values) else None


def _model_of(usage: Sequence[Usage]) -> str | None:
    """The one model that did the step's work, or None when none or several are named."""
    models = {u.model_id for u in usage if u.model_id is not None}
    return models.pop() if len(models) == 1 else None


def _others(usage: Sequence[Usage], offline: bool) -> list[dict[str, Any]]:
    """The further models of the step's calls, each with its own part of the record's counts."""
    found = []
    for other in (other for call in usage for other in call.other_models or []):
        part = Usage(provider="host", **other.model_dump(exclude={"schema_version"}))
        counts = {name: _count(part, name, offline) for name in _COUNTS}
        found.append({"model_id": other.model_id, **counts,
                      "total_tokens": _sum(list(counts.values()))})
    return found


def _record(run_id: str, step: StepRun) -> dict[str, Any]:
    """The usage record of a step run that holds usage."""
    served = _served(step)
    offline = served.usage_kind == _OFFLINE
    counts = {name: _sum([_count(u, name, offline) for u in step.usage]) for name in _COUNTS}
    others = _others(step.usage, offline)
    return {
        **({"other_models": others} if others else {}),
        "run_id": run_id, "step_id": step.id, "agent": served.agent or None,
        "provider": served.provider, "model_id": _model_of(step.usage),
        **{f"requested_{name}": getattr(served.requested, name, None) for name in _ASKED},
        "usage_kind": served.usage_kind, "source": served.source, **counts,
        "total_tokens": _sum(list(counts.values())), "unknown_reason": served.unknown_reason,
        "reported_in_live_totals": not offline,
    }


def read_records(store: RunStorePort, run_id: str) -> list[dict[str, Any]]:
    """Return the run's usage records in step order.

    Args:
        store: The run store.
        run_id: The run.

    Returns:
        list[dict[str, Any]]: One record per step run that holds usage.
    """
    return [_record(run_id, step) for step in store.read_step_runs(run_id) if step.usage]


def _uncounted_call(step: StepRun) -> bool:
    """A model step that called its model and kept no usage: its figures are unknown."""
    return step.node_kind == "model" and step.model_called and not step.usage


def unknown_steps(steps: Sequence[StepRun]) -> list[str]:
    """Return the ids of the steps whose model usage is unknown, in step order.

    Args:
        steps: A run's step runs.

    Returns:
        list[str]: Model steps with no usage at all or with a call that reported none.
    """
    return [step.id for step in steps
            if _uncounted_call(step) or any(map(_unreported, step.usage))]


def _row(step: StepRun, record: dict[str, Any] | None) -> dict[str, Any]:
    """One line of the breakdown: the record's figures, 0 for a step that called no model."""
    missing = None if _uncounted_call(step) else 0
    figures = {name: record[name] if record else missing for name in _FIELDS}
    return {"step_id": step.id, "node_id": step.node_id, **figures,
            "model_id": record["model_id"] if record else None,
            **{f"requested_{name}": record[f"requested_{name}"] if record else None
               for name in _ASKED},
            **({"other_models": record["other_models"]}
               if record and "other_models" in record else {})}


def _lines(store: RunStorePort, run_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]],
                                                      str | None]:
    """Return the run's rows, the rows that count as live, and the run's usage kind."""
    rows, counted, kinds = [], [], set()
    for step in store.read_step_runs(run_id):
        record = _record(run_id, step) if step.usage else None
        row = _row(step, record)
        rows.append(row)
        if record:
            kinds.add(record["usage_kind"])
        if (record and record["reported_in_live_totals"]) or _uncounted_call(step):
            counted.append(row)
    kind = _OFFLINE if _OFFLINE in kinds else "live" if kinds else None
    return rows, counted, kind


def _totals(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Sum every known figure; a field with none known stays unknown.

    total_tokens is the sum of the four field totals, so the known counts of a row that misses
    one are in it; `incomplete` and `incomplete_steps` say that something is missing.
    """
    totals: dict[str, Any] = {}
    for name in _COUNTS:
        known = [row[name] for row in rows if row[name] is not None]
        totals[name] = sum(known) if known or not rows else None
    known = [value for value in totals.values() if value is not None]
    totals["total_tokens"] = sum(known) if known else None
    unknown = [row["step_id"] for row in rows if any(row[name] is None for name in _FIELDS)]
    return {**totals, "incomplete": bool(unknown), "incomplete_steps": unknown}


def breakdown(store: RunStorePort, run_id: str) -> dict[str, Any]:
    """Return the run's per-step breakdown as one JSON document.

    Args:
        store: The run store.
        run_id: The run.

    Returns:
        dict[str, Any]: run_id, baseline_ref, the steps in run order and the live totals.

    Raises:
        RunNotFound: If there is no such run.
    """
    store.get_run(run_id)
    rows, counted, kind = _lines(store, run_id)
    return {"run_id": run_id, "baseline_ref": None, "steps": rows,
            "totals": {**_totals(counted), "usage_kind": kind}}


def live_summary(store: RunStorePort) -> dict[str, Any]:
    """Sum the live records of all live runs; a run with a scripted step is not live.

    A run whose calls kept no usage at all counts as live with unknown figures, as its
    breakdown shows it.

    Args:
        store: The run store.

    Returns:
        dict[str, Any]: The live run ids and their totals; incomplete_steps names each step as
        {run_id, step_id}.
    """
    run_ids, counted = [], []
    incomplete: list[dict[str, str]] = []
    for run_id in store.list_run_ids():
        _, rows, kind = _lines(store, run_id)
        if kind == "live" or (kind is None and rows):
            run_ids.append(run_id)
            counted.extend(rows)
            incomplete.extend({"run_id": run_id, "step_id": step_id}
                              for step_id in _totals(rows)["incomplete_steps"])
    return {"run_ids": run_ids, "totals": {**_totals(counted), "incomplete_steps": incomplete}}


def comparison(store: RunStorePort, run_id: str) -> None:
    """Return the run's comparison against its baseline: none, for every run.

    An offline run never has one (DK-900c-2-i); baselines and the comparison of live runs are
    DK-900c-3, which is not built.

    Args:
        store: The run store.
        run_id: The run.

    Raises:
        RunNotFound: If there is no such run.
    """
    store.get_run(run_id)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: Records and rows show the model asked for. (#DK-900b-2-ii) (#DK-900b-2-iii)
# - 2026-12-26 [python-coder]: New module. Records are read from the step runs, so the counts
#   exist once; a model call that kept no usage is unknown, not 0. (#DK-900c-1) (#DK-900c-1-i)
#   (#DK-900c-2) (#DK-900c-2-i)
# - 2026-12-26 [python-coder]: Further models are listed, known counts stay in the total, a run
#   with only unknown calls is in the live summary; the call records moved to call_record.
#   (#DK-900c-1-i) (#DK-900c-2)
# ====================================================================
