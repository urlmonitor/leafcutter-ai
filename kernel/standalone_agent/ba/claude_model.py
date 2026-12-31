"""
MODULE: kernel.standalone_agent.ba.claude_model
GOAL: Ask the Claude Code process for one model and effort, and refuse any other; hand it the
    shape of an answer and read what it gives back.
BUSINESS CONTEXT: DK-900b-2-ii / -iii. Without a named model the CLI uses the account's default,
    and it can switch models by itself; a step must run on the model set for it or stop.
ARCHITECTURE: The parts of kernel.standalone_agent.ba.claude_host's one call that depend on the
    requested model. Without a request every function leaves the call as it was. The answering
    model is the one that did the step's work (claude_usage); the CLI's small side calls to
    further models are not a switch. A reply that names no model is accepted.
    DK-900b-2-vi: an answer's shape is a plain JSON Schema of the caller; only its hand-over
    (the options, the StructuredOutput tool, the stream) is Claude's and stays in this module.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from typing import Any

import jsonschema

from kernel.contracts.capability import RequestedModel
from kernel.standalone_agent.ba import claude_usage
from kernel.standalone_agent.errors import (
    OutputRejectedError, fail_output_rejected, fail_provider_unavailable,
)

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
_TURNS = 3
#: The highest turn count of a finished call: the CLI also counts the last tool's result.
LAST_TURN = _TURNS + 1
#: How a call that hands over a shape ended without an answer of that shape.
_UNANSWERED = ("error_max_turns", "error_max_structured_output_retries")
_ANSWER_TOOL = "StructuredOutput"
_UNKNOWN_OPTION = re.compile(r"unknown option '?(--[a-z-]+)")
#: What a frame says about answering when the call hands over the shape of the answer.
ANSWER_BY_TOOL = (
    f"Give your answer by calling the {_ANSWER_TOOL} tool once, never as text. You have no other "
    "tool\nand run nothing.")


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


@dataclass(frozen=True)
class ShapedReply:
    """What a call that was given the shape of its answer came to."""

    subtype: str | None
    """How the CLI says the call ended; None when it did not say."""
    answer: str | None
    """The answer that counts: the structured one, else see _choose()."""
    others: tuple[dict[str, str], ...]
    """Every other answer of the call, in order, with the tool's error when it refused it."""
    refusal: str | None
    """Why the answer that counts cannot be used; None leaves that to the caller's checks."""
    requests: int
    """How many requests the call made; num_turns does not tell, a text answer adds no turn."""
    largest: claude_usage.InputTokens | None
    """The input of the largest request when there were several."""


@dataclass(frozen=True)
class _Given:
    """One answer the model gave, through the tool or as text."""

    text: str
    by_tool: bool = False
    fault: str | None = None


def answer_options(schema: dict[str, Any] | None) -> list[str]:
    """Return the options for the form of the answer and the number of turns.

    Args:
        schema: The answer's shape. Claude Code reads draft-07 only, so it is declared as that.

    Returns:
        list[str]: One turn of text without a schema, else the schema, three turns and the
            stream, the only output that still shows an answer the CLI refused.
    """
    if schema is None:
        return ["--output-format", "json", "--max-turns", "1"]
    declared = {**schema, "$schema": "http://json-schema.org/draft-07/schema#"}
    return ["--output-format", "stream-json", "--verbose", "--max-turns", str(_TURNS),
            "--json-schema", json.dumps(declared)]


def _lines(stdout: str) -> list[dict[str, Any]]:
    """The JSON objects of the stream; a line cut off by a broken process is left out.

    Only a line feed ends a line: an answer may hold other line separators unescaped.
    """
    found = []
    for line in filter(str.strip, stdout.split("\n")):
        try:
            entry = json.loads(line)
        except (ValueError, RecursionError) as exc:
            logger.warning("A line of Claude's stream is unreadable: %s", type(exc).__name__)
            continue
        if isinstance(entry, dict):
            found.append(entry)
    return found


def _blocks(entries: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    """The content blocks of every `kind` ('assistant' or 'user') message, in order."""
    found: list[Any] = []
    for entry in entries:
        message = entry.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if entry.get("type") == kind and isinstance(content, list):
            found += content
    return [block for block in found if isinstance(block, dict)]


def _as_text(value: Any) -> str:
    """An answer or error as text: a text itself, everything else as JSON."""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _requests(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The model's messages by id, one per request; the CLI's own notices are none."""
    messages = [entry["message"] for entry in entries
                if entry.get("type") == "assistant" and isinstance(entry.get("message"), dict)]
    return {str(message.get("id")): message for message in messages
            if message.get("model") != "<synthetic>"}


def _answers(entries: list[dict[str, Any]], said: Any) -> list[_Given]:
    """Every answer of the call in order; `said` is the CLI's own copy of the last text."""
    faults = {block.get("tool_use_id"): _as_text(block.get("content"))
              for block in _blocks(entries, "user")
              if block.get("type") == "tool_result" and block.get("is_error") is True}
    found = []
    for block in _blocks(entries, "assistant"):
        if block.get("type") == "tool_use" and block.get("name") == _ANSWER_TOOL:
            given = block.get("input")
            broken = given.get("__unparsedToolInput") if isinstance(given, dict) else None
            raw = broken.get("raw") if isinstance(broken, dict) else None
            found.append(_Given(_as_text(given if raw is None else raw), True,
                                faults.get(block.get("id"))))
        elif isinstance(block.get("text"), str):
            found.append(_Given(block["text"]))
    if isinstance(said, str) and said.strip() not in {given.text.strip() for given in found}:
        found.append(_Given(said))
    return found


def _fits(text: str, schema: dict[str, Any]) -> bool:
    """Say whether a text holds one answer of the shape, read as the callers read it."""
    from kernel.standalone_agent.ba.claude import read_answer  # noqa: PLC0415  (imports us)

    try:
        data = read_answer(text)
    except OutputRejectedError as exc:
        logger.info("A text of the call is no answer: %s", exc)
        return False
    return bool(jsonschema.validators.validator_for(schema)(schema).is_valid(data))


def _choose(given: list[_Given], schema: dict[str, Any]) -> tuple[_Given, str | None]:
    """Choose the answer of a call without a structured one, and say why not to use it.

    A valid last text counts. Otherwise an answer the tool refused does, and is not used. With
    text only, the one valid text counts: a remark may follow it. Without one the last text
    that looks like an object goes to the caller's checks.
    """
    texts = [item for item in given if not item.by_tool]
    if texts and _fits(texts[-1].text, schema):
        return texts[-1], None
    refused = [item for item in given if item.by_tool]
    if refused:
        return refused[-1], "Claude gave no answer of the required shape" + _why(refused[-1].fault)
    valid = [item for item in texts if _fits(item.text, schema)]
    different = len({item.text for item in valid})
    if different > 1:
        return valid[-1], f"Claude gave {different} different answers as text; none was used"
    return (valid or [item for item in texts if "{" in item.text] or texts)[-1], None


def _outcome(
    entries: list[dict[str, Any]], ending: dict[str, Any], schema: dict[str, Any],
) -> tuple[_Given | None, list[_Given], str | None]:
    """The answer of a call that counts, its other answers and why the first cannot be used."""
    shaped = ending.get("structured_output")
    given = _answers(entries, None if shaped is not None else ending.get("result"))
    if shaped is not None:
        taken = [item for item in given if item.by_tool and not item.fault][-1:]
        return _Given(_as_text(shaped)), [item for item in given if item not in taken], None
    counts, refusal = _choose(given, schema) if given else (None, None)
    if ending.get("subtype") in _UNANSWERED:
        faults = [item.fault for item in given if item.fault]
        refusal = f"Claude gave no answer of the required shape within {_TURNS} turns" + _why(
            faults[-1] if faults else None)
    return counts, [item for item in given if item is not counts], refusal


def _why(fault: str | None) -> str:
    """The tool's error as the end of a refusal."""
    return f": {fault[:_REASON_CHARS]}" if fault else ""


def read_stream(stdout: str, schema: dict[str, Any]) -> tuple[str, ShapedReply]:
    """Read the stream of a call that was given the shape of its answer.

    Args:
        stdout: What the process printed; a single result object is a stream of one line.
        schema: The shape the call was given.

    Returns:
        tuple: The CLI's result object as JSON text, the answer that counts as its "result" (the
            whole output when it has no result object), and what the call came to.
    """
    entries = _lines(stdout)
    ending = dict(next((e for e in reversed(entries) if e.get("type") == "result"), {}))
    counts, others, refusal = _outcome(entries, ending, schema)
    if counts and ending.get("subtype") == "success" and ending.get("is_error") is False:
        ending["result"] = counts.text
    messages = _requests(entries)
    return json.dumps(ending) if ending else stdout, ShapedReply(
        subtype=ending.get("subtype"), answer=counts.text if counts else None,
        others=tuple({"answer": item.text, **({"refused_because": item.fault} if item.fault else {})}
                     for item in others),
        refusal=refusal, requests=max(1, len(messages)),
        largest=claude_usage.largest_input(
            [message.get("usage") for message in messages.values()]))


def refuse_unanswered(reply: ShapedReply, *, finished: bool) -> None:
    """Refuse a call that gave no answer of its shape, or none that can be used.

    The refusal names no damaged JSON, so the step is not asked again by itself.

    Args:
        reply: What the call came to.
        finished: The call passed the checks of a finished one. Before them only a call whose
            turns or own repeats ran out is refused.

    Raises:
        OutputRejectedError: If there is a reason not to use the answer.
    """
    if reply.refusal and (finished or reply.subtype in _UNANSWERED):
        fail_output_rejected(reply.refusal)


def refuse_older_cli(stderr: str | None) -> None:
    """Stop when Claude Code ended because it does not know an option of the call.

    Raises:
        ProviderUnavailableError: If it named such an option.
    """
    unknown = _UNKNOWN_OPTION.search(stderr or "")
    if unknown:
        fail_provider_unavailable(
            f"The installed Claude Code does not know the option {unknown[1]}. Update Claude Code "
            "('claude update'), then continue the run")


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
# - 2026-12-29 [python-coder]: Requests are counted by message, every answer of a call is kept,
#   and an older CLI is named. (#DK-900b-2-vi)
# - 2026-12-28 [python-coder]: The shape of an answer: its options, reading the stream and the
#   refusal when no such answer came. (#DK-900b-2-vi)
# - 2026-12-28 [python-coder]: New module; claude_host is near the file limit. (#DK-900b-2-ii) (#DK-900b-2-iii)
# - 2026-12-28 [python-coder]: No remap of retired names, a full name matches exactly, and
#   is_model_name() for the settings. (#DK-900b-2-iii)
# ====================================================================
