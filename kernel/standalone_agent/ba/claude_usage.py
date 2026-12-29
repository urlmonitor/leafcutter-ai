"""
MODULE: kernel.standalone_agent.ba.claude_usage
GOAL: Read the token counts of one Claude Code JSON reply, for every model it names.
BUSINESS CONTEXT: DK-900c-1. The reply's `usage` block covers the main loop only; `modelUsage`
    lists every model, internal calls included, and repeats the main one. The totals of a call
    are therefore `modelUsage`, never both added together.
ARCHITECTURE: Pure reading, no refusals: a count that is missing or invalid is None and named.
    A failed reply's output count can be a placeholder of a cut-off stream, so it is None unless
    the failure is one that ends a finished answer. claude_host decides what to refuse. One Usage per call: its counts cover every model, its
    model_id is the model that did the step's work and other_models says which part of the
    counts the further models used.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any, TypedDict

from kernel.contracts.capability import ModelTokens, Usage

_OUTPUT_LIMIT = re.compile(r"exceeded the \d+ output token maximum")

# count -> (name in `usage`, name in a `modelUsage` entry)
_NAMES = {
    "cache_read": ("cache_read_input_tokens", "cacheReadInputTokens"),
    "cache_write": ("cache_creation_input_tokens", "cacheCreationInputTokens"),
    "input": ("input_tokens", "inputTokens"),
    "output": ("output_tokens", "outputTokens"),
}


@dataclass(frozen=True)
class Reading:
    """What a reply says about its own cost."""

    usage: Usage
    """The call's counts over all models."""
    missing: tuple[str, ...]
    """The reply's names of the counts that are missing or invalid."""
    block: bool
    """The reply has a `usage` block."""
    main_tokens: int
    """The known tokens of the main loop, which the assignment's budget is about."""
    bad_cost: bool
    """A cost is given that is not a finite, non-negative number."""


def _number(value: Any) -> int | None:
    """One token count, or None when it is not a non-negative integer."""
    return value if type(value) is int and value >= 0 else None


def _money(value: Any) -> float | None:
    """One cost, or None when it is absent or not a finite, non-negative number."""
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        return None
    return float(value)


def _counts(raw: dict[str, Any], side: int, absent_cache: int | None) -> dict[str, int | None]:
    """The four counts of one block; an absent cache count is `absent_cache`."""
    found = {}
    for key, names in _NAMES.items():
        default = absent_cache if key.startswith("cache_") else None
        found[key] = _number(raw.get(names[side], default))
    return found


def _models(reply: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The `modelUsage` entries; empty when none of them holds a single count."""
    raw = reply.get("modelUsage")
    if not isinstance(raw, dict):
        return {}
    entries = {name: entry if isinstance(entry, dict) else {} for name, entry in raw.items()}
    counted = any(names[1] in entry for entry in entries.values() for names in _NAMES.values())
    return entries if counted else {}


def _only_model(reply: dict[str, Any]) -> str | None:
    """The one model the reply names, when it gives no counts per model."""
    raw = reply.get("modelUsage")
    return next(iter(raw)) if isinstance(raw, dict) and len(raw) == 1 else None


def _working(
    per_model: dict[str, dict[str, int | None]], main: dict[str, int | None],
) -> str:
    """The model of the main loop: its entry matches the `usage` block, or covers it."""
    for name, counts in per_model.items():
        if counts == main:
            return name
    covering = [name for name, counts in per_model.items()
                if all((counts[key] or 0) >= (main.get(key) or 0) for key in _NAMES)]
    return max(covering or per_model, key=lambda name: per_model[name]["output"] or 0)


class _Tokens(TypedDict):
    """The four count fields of Usage and ModelTokens."""

    input_tokens: int | None
    output_tokens: int | None
    cache_write_tokens: int | None
    cache_read_tokens: int | None


def _tokens(counts: dict[str, int | None]) -> _Tokens:
    """The four counts as Usage names them; input_tokens is the total with both cache parts."""
    parts = [counts.get(key) for key in ("input", "cache_read", "cache_write")]
    known = [value for value in parts if value is not None]
    return {
        "input_tokens": sum(known) if len(known) == len(parts) else None,
        "output_tokens": counts.get("output"), "cache_write_tokens": counts.get("cache_write"),
        "cache_read_tokens": counts.get("cache_read")}


class InputTokens(TypedDict):
    """The input of one request: its total and the two cache parts of it."""

    input_tokens: int
    cache_write_tokens: int
    cache_read_tokens: int


def largest_input(blocks: list[Any]) -> InputTokens | None:
    """The input of the largest of several requests.

    Args:
        blocks: The `usage` block of each request's message.

    Returns:
        InputTokens: None for a single request, or when one of them did not report its input.
    """
    found: list[InputTokens] = []
    for block in blocks:
        counts = _tokens(_counts(block, 0, None)) if isinstance(block, dict) else None
        if counts is None or counts["input_tokens"] is None:
            return None
        found.append({"input_tokens": counts["input_tokens"],
                      "cache_write_tokens": counts["cache_write_tokens"] or 0,
                      "cache_read_tokens": counts["cache_read_tokens"] or 0})
    return max(found, key=lambda one: one["input_tokens"]) if len(found) > 1 else None


def _added(blocks: list[dict[str, int | None]]) -> dict[str, int | None]:
    """Add the models' counts field by field; unknown as soon as one model's count is."""
    total: dict[str, int | None] = {}
    for key in _NAMES:
        known = [value for block in blocks if (value := block.get(key)) is not None]
        total[key] = sum(known) if len(known) == len(blocks) else None
    return total


def _final(reply: dict[str, Any], exit_code: int) -> bool:
    """Say whether the reply's counts are the finished call's.

    A successful reply is. Of the failed ones only the turn limit, the limit of refused structured
    answers and the output token limit are known to end a finished answer; every other may carry what a stream had counted when it broke.
    """
    if exit_code == 0 and reply.get("is_error") is False:
        return True
    if reply.get("subtype") in ("error_max_turns", "error_max_structured_output_retries"):
        return True
    return reply.get("api_error_status") is None and bool(
        _OUTPUT_LIMIT.search(str(reply.get("result"))))


def _unfinished(
    main: dict[str, int | None], per_model: dict[str, dict[str, int | None]],
) -> None:
    """Make unknown what a failed reply cannot vouch for: the output, or all of an empty one."""
    blocks = [main, *per_model.values()]
    empty = not any(count for counts in blocks for count in counts.values())
    for counts in blocks:
        for key in counts:
            if empty or key == "output":
                counts[key] = None


def read(
    reply: dict[str, Any], elapsed: int, *, absent_cache: int | None, exit_code: int = 0,
) -> Reading:
    """Read the usage of one parsed reply.

    Args:
        reply: The CLI's JSON envelope.
        elapsed: The call's duration in milliseconds.
        absent_cache: What an absent cache count means: None (unknown) or 0.
        exit_code: The process's exit code.

    Returns:
        Reading: The usage per model and what could not be read.
    """
    block = reply.get("usage")
    main = _counts(block, 0, absent_cache) if isinstance(block, dict) else {}
    entries = _models(reply)
    per_model = {name: _counts(entry, 1, absent_cache) for name, entry in entries.items()}
    cost = reply.get("total_cost_usd")
    missing = [_NAMES[key][0] for key, value in main.items() if value is None]
    missing += [f"{name}.{_NAMES[key][1]}" for name, counts in per_model.items()
                for key, value in counts.items() if value is None]
    model, others = _only_model(reply), None
    if per_model:
        model = _working(per_model, main)
    main_tokens = sum(value for value in main.values() if value is not None)
    if not _final(reply, exit_code):
        _unfinished(main, per_model)
    counts = main
    if per_model:
        counts = _added(list(per_model.values()))
        others = [ModelTokens(model_id=name, **_tokens(found))
                  for name, found in per_model.items() if name != model] or None
    usage = Usage(
        provider="host", model_id=model, calls=1, duration_ms=elapsed, cost_usd=_money(cost),
        cost_provenance="reported" if _money(cost) is not None else "unavailable",
        other_models=others, **_tokens(counts))
    return Reading(
        usage=usage, missing=tuple(missing), block=isinstance(block, dict),
        main_tokens=main_tokens,
        bad_cost=cost is not None and _money(cost) is None)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: largest_input() reads the requests of one call. (#DK-900b-2-vi)
# - 2026-12-28 [python-coder]: A call that ran out of structured answers is finished. (#DK-900b-2-vi)
# - 2026-12-26 [python-coder]: A failed reply's output is unknown unless a turn or output
#   limit ended it; a failed reply of only zeros reports nothing. (#DK-900c-1-i)
# - 2026-12-26 [python-coder]: New module. The counts cover every model of `modelUsage`; absent
#   cache counts are unknown where the caller asks for that. (#DK-900c-1) (#DK-900c-1-i)
# ====================================================================
