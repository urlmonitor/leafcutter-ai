"""
MODULE: kernel.graphs.model_step_repeat
GOAL: Build the one repeat of a model step whose answer was refused for what it held.
BUSINESS CONTEXT: DK-900b-2-v, -vii, -ix and -xii. A damaged JSON answer, files the role's
    own check refused for their content, an incomplete answer of a build step, or a coder's
    forbidden or undeclared file are asked for once more with the reason.
ARCHITECTURE: Pure function over the step and a copy of the recorded state; the caller
    (kernel.graphs.runtime.run_model_step_once) runs the repeat. Re-exported by
    kernel.graphs.model_step. ModelStep is imported for typing only.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from kernel.standalone_agent.errors import OutputRejectedError
from kernel.standalone_agent.families.profiles import PROFILES

if TYPE_CHECKING:
    from kernel.graphs.model_step import ModelStep

__all__ = ["repeated_step"]

_REFUSED_KEY = "refused_answer"
_REFUSED_TEXT = (
    "The previous answer to this assignment could not be read as JSON. What was wrong: "
    "{detail}\n"
    "Give the complete answer again as valid JSON. Escape quotes, backslashes and line "
    "breaks inside file texts."
)
_FINDINGS_TEXT = (
    "The files of the previous answer to this assignment were refused. Why:\n"
    "{detail}\n"
    "Give the complete set of files again, with every fault corrected."
)
#: For a role that decides and proposes no file.
_DECISION_TEXT = (
    "The previous answer to this assignment was refused. Why:\n"
    "{detail}\n"
    "Give the complete answer again, with every fault corrected."
)
#: The most characters one line of reasons, and all of them together, may add to the call.
_LINE_LIMIT, _REASONS_LIMIT = 1000, 8000
_SHORTENED = " [shortened]"


def _bounded(findings: str) -> str:
    """The reasons, cut so that they cannot use up the step's allowance; a cut one says so.

    Each line is cut on its own first, so that one long reason does not push out the others.
    """
    lines = [line if len(line) <= _LINE_LIMIT else line[:_LINE_LIMIT] + _SHORTENED
             for line in findings.splitlines()]
    text = "\n".join(lines)
    if len(text) <= _REASONS_LIMIT:
        return text
    return f"{text[:_REASONS_LIMIT]}\n[the list of reasons is shortened here]"


def _message(exc: BaseException, role: object) -> str | None:
    """The text telling the model why its answer was refused; None when it is not repeated."""
    damaged = getattr(exc, "damaged_json", None)
    if damaged:
        return _REFUSED_TEXT.format(detail=damaged)
    findings = getattr(exc, "content_findings", None)
    if not findings:
        return None
    profile = PROFILES.get(str(role))
    text = _DECISION_TEXT if profile is not None and profile.decision_file else _FINDINGS_TEXT
    return text.format(detail=_bounded(findings))


def repeated_step(
    step: ModelStep, state: Mapping[str, Any], exc: BaseException,
) -> tuple[ModelStep, dict[str, Any]] | None:
    """Return the step and state of the one repeat after an answer refused for its content.

    Only an exact OutputRejectedError that carries damaged_json or content_findings is
    repeated, and not a step that already names the key refused_answer. The refused answer
    itself is not sent; the recorded state of the run is not changed (the state is a copy).
    The new key stands before "proposals", which sets everything behind it apart as data.

    Args:
        step: The step whose call was refused.
        state: The run's recorded state.
        exc: What the step raised.

    Returns:
        tuple: The step with one further state key and the state copy holding it; None when
            the step is not to be asked again.
    """
    if type(exc) is not OutputRejectedError or _REFUSED_KEY in step.state_keys:
        return None
    text = _message(exc, step.assignment.get("role"))
    if text is None:
        return None
    keys = list(step.state_keys)
    keys.insert(keys.index("proposals") if "proposals" in keys else len(keys), _REFUSED_KEY)
    return replace(step, state_keys=tuple(keys)), {**state, _REFUSED_KEY: text}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: Moved here from model_step; a refusal for content_findings is
#   repeated too, with its own message under the same key. (#DK-900b-2-vii)
# - 2026-12-30 [python-coder]: The reasons are cut per line and in total, and say so: field names
#   are the author's and unbounded. (#DK-900b-2-vii)
# - 2027-01-02 [python-coder]: A role that decides is not told to give files again.
#   (#DK-900b-1-xix)
# ====================================================================
