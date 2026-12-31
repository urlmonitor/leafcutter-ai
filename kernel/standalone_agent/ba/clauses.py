"""
MODULE: kernel.standalone_agent.ba.clauses
GOAL: The Given, When and outcomes of one drafted requirement: what the analyst is told about
    them, the shape and the check of what it hands over, and the lines and test intents they become.
BUSINESS CONTEXT: DK-900b-2-x. Later steps design one test per outcome line of a requirement. As
    one string the outcomes ended in one sentence with one test intent for all of them.
ARCHITECTURE: Pure functions and constants, no I/O. Both forms of the live call
    (kernel.standalone_agent.ba.claude) share the rule, the shape and the check;
    kernel.standalone_agent.ba.records renders every behavior through criteria_text and
    intent_entries. Code never splits or completes a text: the analyst separates the outcomes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from kernel.standalone_agent.errors import fail_output_rejected

_MAX_CHARS = 2000
#: The shape of a nonempty single-line string of at most 2000 characters, as text_ok checks it.
LINE: dict[str, Any] = {
    "type": "string", "maxLength": _MAX_CHARS, "pattern": r"^[^\r\n]*[^\s][^\r\n]*$"}
#: The shape of the text fields every entry has.
TEXTS: dict[str, Any] = {
    "title": LINE, "given": LINE, "when": LINE,
    "then": {"type": "array", "minItems": 1, "uniqueItems": True, "items": LINE}}
#: What both frames say about the outcomes and the wording of the texts.
OUTCOMES_RULE = """"then" is an array of strings, one for each outcome, each a single line of at most 2000 characters.
An outcome is one observable result that a test can check on its own. Never join several outcomes
in one string, with "and", a semicolon or otherwise: give each its own string, also what must not
happen and what stays as it is. All outcomes of an entry belong to its one behavior.
"given", "when" and each outcome go on after the word Given, When, Then or And, which is written
for you: leave that word and the closing mark out and begin in lower case, except with a name."""


@dataclass(frozen=True)
class Behavior:
    """One resolved title, Given, When and list of outcomes.

    The source is deliberately opaque to the renderer: kernel.standalone_agent.ba.scripted
    builds one from the flow's own acceptance_scenarios; kernel.standalone_agent.ba.claude
    builds one from a live provider's response. Neither is privileged.
    """

    title: str
    given: str
    when: str
    outcomes: tuple[str, ...]
    """Each one a single-line string and one observable result."""


def text_ok(value: object, *, may_be_empty: bool = False) -> bool:
    """True for a single-line string of at most 2000 characters, nonempty unless allowed."""
    return (isinstance(value, str) and (may_be_empty or bool(value.strip()))
            and len(value) <= _MAX_CHARS and len(value.splitlines()) <= 1)


def _cleaned(text: str) -> str:
    """The text without the spaces and closing marks around it; the renderer sets its own."""
    return text.strip().rstrip(".,").strip()


def read_behavior(draft: dict[str, Any]) -> Behavior:
    """Check the text fields of one answered entry and return them cleaned.

    Args:
        draft: One entry of the answer that holds title, given, when and then.

    Returns:
        Behavior: The entry's texts, one item per outcome.

    Raises:
        OutputRejectedError: If a text is empty or not a single line, or "then" is anything but
            a list of such texts that all differ.
    """
    texts = [draft["title"], draft["given"], draft["when"]]
    if not all(text_ok(text) for text in texts) or not all(_cleaned(text) for text in texts[1:]):
        fail_output_rejected("Expected nonempty single-line Claude BA clauses")
    then = draft["then"]
    outcomes = [_cleaned(item) for item in then if text_ok(item)] if isinstance(then, list) else []
    # Two outcomes the rule check reads as the same clause would be one line with two entries.
    distinct = {" ".join(item.split()) for item in outcomes if item}
    if not distinct or len(distinct) != len(then):
        fail_output_rejected('Expected "then" to list separate outcomes, each a nonempty single line')
    return Behavior(draft["title"].strip(), _cleaned(draft["given"]), _cleaned(draft["when"]),
                    tuple(outcomes))


def criteria_text(behavior: Behavior) -> str:
    """Build the criteria: a Given, a When and a Then line, and an And line per further outcome."""
    lines = [f"{word} {text.strip()}," for word, text in
             (("Given", behavior.given), ("When", behavior.when)) if text]
    words = ["Then", *["And"] * len(behavior.outcomes)]
    results = [f"{word} {text.strip()}" for word, text in zip(words, behavior.outcomes) if text]
    if results:
        lines.append(",\n".join(results) + ".")
    return "\n".join(lines) if lines else behavior.title


def intent_entries(behavior: Behavior, reason: str) -> list[dict[str, object]]:
    """Return one test intent per outcome line, whose clause is that line's text."""
    return [{"clause": text.strip().rstrip(".") + ".", "needs_test": True, "reason": reason}
            for text in behavior.outcomes or (behavior.title,)]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: New module. The outcomes are a list from the answer to the record;
#   Behavior and the text checks moved here from records and claude. (#DK-900b-2-x)
# ====================================================================
