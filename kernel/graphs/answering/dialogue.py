"""
MODULE: kernel.graphs.answering.dialogue
GOAL: `leafcutter answer`: show the waiting questions to a person at a terminal, read their
    answer or confirmed cancel, and hand it to the one operation with the channel "terminal".
BUSINESS CONTEXT: DK-900f-1, -ii, -iv / ADR-085 section 2.4. Nothing is asked and no key is read
    unless a person's terminal runs it. Agents write the question text, so it is shown with its
    control characters made visible: it cannot move the cursor or paint a prompt.
ARCHITECTURE: A console is interactive(), read(prompt) -> str | None and write(text). The real
    one reads stdin and writes stderr, because stdout carries the command's one JSON object. It
    also has incomplete(): an answer is one line, so what else arrived with it (a pasted text
    with line breaks) is taken off the terminal, where a shell would run it, and the answer is
    refused; so is a line the terminal cut.
"""

from __future__ import annotations

import logging
import re
import sys
from typing import Any, Protocol

from kernel.graphs.answering import operations
from kernel.graphs.answering.waiting import waiting_questions
from kernel.graphs.run_control import HOST_CLI_MARKERS, Refusal
from kernel.interaction import channel_proof, os_user

logger = logging.getLogger(__name__)

_CHANNEL = "terminal"
_CANCEL_WORD = ":cancel"
#: A pasted text is complete once nothing more arrived for this long.
_QUIET_S = 0.3
# C0 and C1 controls and DEL (tab and newline stay), bidirectional controls, line separators.
_UNSAFE = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]")


class Console(Protocol):
    """Where the person reads and types."""

    def interactive(self) -> bool:
        """Return True if a person's terminal feeds the input."""

    def read(self, prompt: str) -> str | None:
        """Return one typed line, or None at the end of input."""

    def write(self, text: str) -> None:
        """Show text."""


class RealConsole:
    """The terminal of the process: input from stdin, everything shown on stderr."""

    #: Why the last line read is not the whole line, if the terminal cut it.
    _cut: str | None = None

    def interactive(self) -> bool:
        """Return True only if stdin is a real terminal or console."""
        try:
            return (sys.stdin is not None and sys.stdin.isatty()
                    and os_user.is_console(sys.stdin.fileno()))
        except (OSError, ValueError) as exc:
            logger.warning("cannot look at the input: %s", exc)
            return False

    def read(self, prompt: str) -> str | None:
        """Show the prompt and return the typed line without its end, None at end of input."""
        sys.stderr.write(prompt)
        sys.stderr.flush()
        self._cut = None
        try:
            line = sys.stdin.readline()
        except UnicodeDecodeError as exc:  # a cut in the middle of a character
            logger.warning("the line cannot be read: %s", exc)
            self._cut = "the line could not be read as text (a character arrived incomplete)"
            return ""
        if not line:
            return None
        text = line.rstrip("\r\n")
        limit = os_user.LINE_LIMIT
        if limit is not None and len(text.encode("utf-8", "surrogateescape")) >= limit:
            self._cut = f"the line is too long for this terminal, which keeps {limit} bytes of one line"
        return text

    def incomplete(self) -> str | None:
        """Take the rest of the input off the terminal; say why the last line is not all of it."""
        try:
            rest = os_user.take_pending(sys.stdin.fileno(), _QUIET_S)
        except (OSError, ValueError) as exc:
            logger.warning("cannot look for further input: %s", exc)
            return "the terminal cannot be checked for further input"
        if rest.strip():
            return "more than one line arrived (a pasted text with line breaks)"
        return self._cut

    def write(self, text: str) -> None:
        """Write one block to stderr."""
        sys.stderr.write(text + "\n")


def visible(text: str) -> str:
    """Return text with every control character but newline and tab written out as an escape."""
    return _UNSAFE.sub(lambda found: repr(found.group())[1:-1], text.replace("\r\n", "\n"))


def _read(console: Console, prompt: str) -> str | None:
    """Read one line; Ctrl-C reads as the end of input, so nothing is written after it."""
    try:
        return console.read(prompt)
    except KeyboardInterrupt:
        logger.info("the person interrupted the command")
        return None


def _left_over(console: Console) -> str | None:
    """Ask a console that reads typed input whether the last line was all of it."""
    check = getattr(console, "incomplete", None)  # an injected console holds no typed input
    return check() if check else None


def _require_whole(console: Console) -> None:
    """Refuse a line that is only a part of what the person entered.

    Raises:
        Refusal: input_incomplete; nothing is recorded or cancelled then.
    """
    why = _left_over(console)
    if why:
        raise Refusal("input_incomplete", (
            f"Only part of your input could be read: {why}. Nothing was recorded and the "
            "question keeps waiting. Run `leafcutter answer` again and enter the answer as "
            "one line without line breaks."))


def _show(console: Console, questions: list[dict[str, Any]]) -> None:
    """Show every waiting question with its run, its text and its choices."""
    if not questions:
        console.write("No question is waiting for you.")
    for item in questions:
        note = "" if item["answerable"] else " (cannot be answered here)"
        console.write(f"\n=== run {visible(item['run_id'])}{note}")
        console.write(visible(item["question"]))
        for choice in item["choices"]:
            console.write(visible(
                f"  [{choice['id']}] {choice['label']}: {choice['consequences']}"))


def _response(line: str, choices: list[dict[str, Any]]) -> dict[str, str]:
    """Read "<choice id>", "<choice id> -- <text>" or any other text as the answer object."""
    offered = {choice["id"] for choice in choices}
    head, separator, tail = line.partition(" -- ")
    if head.strip() not in offered:
        return {"free_text": line}
    chosen = {"choice_id": head.strip()}
    if separator and tail.strip():
        chosen["free_text"] = tail.strip()
    return chosen


def _pick(ctx: operations.Context, console: Console, questions: list[dict[str, Any]]
          ) -> dict[str, Any] | None:
    """Return the question of the run the person names, None when they leave."""
    typed = (_read(console, "\nRun id to answer (Enter or q to leave): ") or "").strip()
    if typed in ("", "q"):
        return None
    item = next((q for q in questions if q["run_id"] == typed), None)
    if item is None:
        operations.load_run(ctx.store, typed)
        raise Refusal("not_pending", f"Run {typed} has no question waiting for you.")
    if not item["answerable"]:
        operations.load_run(ctx.store, typed)  # refuses a decision run by its own reason
    return item


def _cancel(ctx: operations.Context, console: Console, key: bytes, run_id: str
            ) -> dict[str, Any] | None:
    """Cancel the run after the person confirms; anything but yes declines."""
    word = _read(console, f"Cancel run {run_id}? The run ends for good. [y/N] ")
    _require_whole(console)
    if (word or "").strip().lower() not in ("y", "yes"):
        console.write("Not cancelled; the run keeps waiting.")
        return None
    proof = channel_proof.compute_proof(key, run_id, "cancel", 0, _CHANNEL, {})
    done = operations.cancel(ctx, run_id, operations.Claim(_CHANNEL, proof))
    console.write(f"Run {run_id} is cancelled.")
    return {"run_id": done["run_id"], "channel": done["channel"]}


def _take(ctx: operations.Context, console: Console, key: bytes, item: dict[str, Any],
          result: dict[str, Any]) -> None:
    """Read the answer to one question and act on it."""
    run_id, interaction_id = item["run_id"], item["interaction_id"]
    line = (_read(console, f"Your answer ({_CANCEL_WORD} cancels the run): ") or "").strip()
    _require_whole(console)
    if not line:
        console.write("No answer given; nothing was changed.")
    elif line == _CANCEL_WORD:
        result["cancelled"] = _cancel(ctx, console, key, run_id)
    else:
        response = _response(line, item["choices"])
        proof = channel_proof.compute_proof(
            key, run_id, interaction_id, item["state_revision"], _CHANNEL, response)
        result["answered"] = operations.submit(
            ctx, run_id, interaction_id, item["state_revision"], response,
            operations.Claim(_CHANNEL, proof))
        console.write(f"Recorded; run {run_id} continues.")


def answer(ctx: operations.Context, console: Console) -> dict[str, Any]:
    """Run the interactive command.

    Returns:
        dict: {questions, answered, cancelled}.

    Raises:
        Refusal: agent_session or input_not_interactive before anything is read or asked,
            input_incomplete for an answer that did not arrive whole, or the refusal of the
            answer or cancel.
    """
    if any(ctx.environ.get(marker) for marker in HOST_CLI_MARKERS):
        text = ("This command was started inside an agent session. Only the person answers: "
                "run `leafcutter answer` in your own terminal.")
        raise Refusal("agent_session", text)
    if not console.interactive():
        text = ("The input does not come from an interactive terminal. Run `leafcutter answer` "
                "directly in a terminal.")
        raise Refusal("input_not_interactive", text)
    questions = waiting_questions(ctx.store, ctx.routes)
    key = operations.answer_key(ctx, [item["run_id"] for item in questions])
    result: dict[str, Any] = {"questions": questions, "answered": None, "cancelled": None}
    _show(console, questions)
    try:
        item = _pick(ctx, console, questions) if questions else None
        if item is not None:
            _take(ctx, console, key, item, result)
    finally:
        _left_over(console)  # whatever is still typed would reach the shell
    return result


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-27 [python-coder]: A text that did not arrive whole is refused and taken off the
#   terminal. (#DK-900d-3)
# - 2026-12-25 [python-coder]: The terminal dialogue; question text is shown with control
#   characters escaped, the record and the JSON keep it unchanged. (#DK-900f-1) (#DK-900f-1-ii)
# ====================================================================
