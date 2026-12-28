"""
MODULE: kernel.standalone_agent.ba.claude_model
GOAL: Ask the Claude Code process for one model and effort, and refuse any other.
BUSINESS CONTEXT: DK-900b-2-ii / -iii. Without a named model the CLI uses the account's default,
    and it can switch models by itself; a step must run on the model set for it or stop.
ARCHITECTURE: The parts of kernel.standalone_agent.ba.claude_host's one call that depend on the
    requested model. Without a request every function leaves the call as it was. The answering
    model is the one that did the step's work (claude_usage); the CLI's small side calls to
    further models are not a switch. A reply that names no model is accepted.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

from kernel.contracts.capability import RequestedModel
from kernel.standalone_agent.errors import fail_provider_unavailable

logger = logging.getLogger(__name__)

#: Beats --effort when set, so it must not reach the process.
_EFFORT_VARIABLE = "CLAUDE_CODE_EFFORT_LEVEL"
#: Each turns one of the CLI's own model switches off; the last one its silent replacement
#: of a retired model name.
_NO_SWITCH = (
    "CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK", "CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK",
    "CLAUDE_CODE_DISABLE_LEGACY_MODEL_REMAP")
_ALIASES = ("fable", "opus", "sonnet", "haiku")
#: What a model in the settings may be, besides a name a person mapped an alias to.
ALLOWED_NAMES = f"{', '.join(_ALIASES)} or a full claude- name"
_FULL_NAME = re.compile(r"claude-[a-z0-9.-]+(?:@\d{8})?")
#: What a model's id may carry behind the full name asked for.
_DATE_SUFFIX = r"(?:[-@]\d{8})?"
_LONG_CONTEXT = "[1m]"
_REASON_CHARS = 300


def options(requested: RequestedModel | None) -> list[str]:
    """Return the command line options that ask for the model and effort."""
    if requested is None:
        return []
    effort = ["--effort", requested.effort] if requested.effort else []
    return ["--model", requested.model, *effort]


def process_settings(requested: RequestedModel | None) -> dict[str, Any]:
    """Return the further arguments of the process start: with a request, its environment.

    The environment is a copy of this process's own, which stays unchanged.
    """
    if requested is None:
        return {}
    environment = {name: value for name, value in os.environ.items() if name != _EFFORT_VARIABLE}
    environment.update(dict.fromkeys(_NO_SWITCH, "1"))
    return {"env": environment}


def refuse_reported_error(requested: RequestedModel | None, stdout: str) -> None:
    """Stop with Claude's own reason when it answered the requested call with an error.

    Args:
        requested: The model asked for; None changes nothing.
        stdout: What the process printed.

    Raises:
        ProviderUnavailableError: If the reply is an error that gives a reason.
    """
    if requested is None:
        return
    try:
        reply = json.loads(stdout)
    except (ValueError, RecursionError) as exc:
        logger.warning("Claude's output holds no reason to read: %s", type(exc).__name__)
        return
    if not isinstance(reply, dict) or reply.get("is_error") is not True:
        return
    reason = reply.get("result")
    if isinstance(reason, str) and reason.strip():
        fail_provider_unavailable(
            f"Claude did not complete the request for size {requested.tier} (model "
            f"{requested.model}): {reason.strip()[:_REASON_CHARS]}")


def _mapped(alias: str) -> str | None:
    """The deployment the person mapped an alias to; None when it is not mapped."""
    return os.environ.get(f"ANTHROPIC_DEFAULT_{alias.upper()}_MODEL")


def is_model_name(model: str) -> bool:
    """Say whether a configured model can be asked for and recognised in the answer."""
    name = model.removesuffix(_LONG_CONTEXT)
    if name in _ALIASES or _FULL_NAME.fullmatch(name):
        return True
    return any((_mapped(alias) or "").removesuffix(_LONG_CONTEXT) == name for alias in _ALIASES)


def _expected(model: str) -> str:
    """The alias or full name the answering model's id is compared with.

    An alias the person has mapped to a deployment of their own is compared with that name.
    """
    name = model.removesuffix(_LONG_CONTEXT)
    if name in _ALIASES:
        name = _mapped(name) or name
    return name.removesuffix(_LONG_CONTEXT)


def _is_answer_of(model: str, answering: str) -> bool:
    """An alias takes any model of its family; a full name itself, with or without a date."""
    expected = _expected(model)
    answered = answering.removesuffix(_LONG_CONTEXT)
    if expected in _ALIASES:
        return expected in answered
    return re.fullmatch(re.escape(expected) + _DATE_SUFFIX, answered) is not None


def refuse_other_model(requested: RequestedModel | None, answering: str | None) -> None:
    """Refuse an answer of another model than the one asked for.

    Args:
        requested: The model asked for; None changes nothing.
        answering: The model the reply names for the step's work; None when it names none.

    Raises:
        ProviderUnavailableError: If another model answered.
    """
    if requested is None or answering is None or _is_answer_of(requested.model, answering):
        return
    fail_provider_unavailable(
        f"size {requested.tier} asks for the model {requested.model}, but {answering} "
        "answered; the answer was not used")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: New module; claude_host is near the file limit. (#DK-900b-2-ii) (#DK-900b-2-iii)
# - 2026-12-28 [python-coder]: No remap of retired names, a full name matches exactly, and
#   is_model_name() for the settings. (#DK-900b-2-iii)
# ====================================================================
