"""
MODULE: kernel.graphs.record_fields
GOAL: The rules for what a run record says about a run: its name, its run kind and why it failed.
BUSINESS CONTEXT: DK-900e-2-iv. A person must see what each decision run is about and why it
    stopped; the kernel service records it and the run list derives it for runs recorded earlier.
ARCHITECTURE: Pure rules over plain values, shared by the writer (kernel.service) and the reader
    (kernel.graphs.run_facts). Codes, recognised beginnings and words are data in
    run_states.json. Loads no LangGraph.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from kernel.contracts.enums import RunStatus
from kernel.contracts.run import RunEvent
from kernel.persistence.base import EndReason

DECISION = "decision"
_NAME_LENGTH = 100
_STATES_FILE = Path(__file__).with_name("run_states.json")
_FAILED = frozenset({RunStatus.PARTIAL, RunStatus.BLOCKED, RunStatus.FAILED})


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


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder]: One rule for the name and the end reason, used by the service
#   that writes the record and by the reader of older records. (#DK-900e-2-iv)
# ====================================================================
