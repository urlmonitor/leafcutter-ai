"""
MODULE: kernel.graphs.answering.commands
GOAL: The arguments of `answer`, `submit`, `relay` and `cancel`.
BUSINESS CONTEXT: DK-900f-1. Atlas and the terminal reach the same two operations; no option
    switches a check off. `relay` is for an agent session (DK-900f-1-v).
ARCHITECTURE: Builds the operations context from what kernel.graphs.cli passes. The console,
    the config folder and the clock are Python-only parameters for tests; no option, variable
    or file of an install can set them. `submit` and `relay` read one JSON object from stdin.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from kernel.contracts.base import utc_now
from kernel.graphs import run_control
from kernel.graphs.answering import dialogue, operations, relaying
from kernel.graphs.routes import ROUTES, Route
from kernel.graphs.run_control import Refusal
from kernel.interaction import channel_proof
from kernel.persistence.base import RunRecordContended
from kernel.persistence.run_store import RunStoreCorrupt

logger = logging.getLogger(__name__)

ANSWER_COMMANDS = ("answer", "submit", "relay", "cancel")
_OPTIONS = ("--channel", "--proof")
_POSITIONAL = {"answer": 0, "submit": 3, "relay": 3, "cancel": 1}
_WITHOUT_OPTIONS = ("answer", "relay")


def _parse(name: str, argv: Sequence[str]) -> tuple[list[str], operations.Claim]:
    """Split the arguments into positions and the channel claim, or refuse."""
    count = _POSITIONAL[name]
    words, rest = list(argv[:count]), list(argv[count:])
    options = dict(zip(rest[0::2], rest[1::2], strict=False))
    usage = f"'{name}' takes: {' '.join(run_control.COMMANDS[name]['arguments']) or 'no argument'}."
    if (len(words) != count or any(w.startswith("-") for w in words) or len(rest) % 2
            or len(options) * 2 != len(rest) or not set(options) <= set(_OPTIONS)
            or (name in _WITHOUT_OPTIONS and rest)
            or options.get("--channel", "atlas") not in ("atlas", "terminal")):
        raise Refusal("usage", usage)
    return words, operations.Claim(options.get("--channel"), options.get("--proof"))


def _stdin_object() -> object:
    """Return the JSON value on stdin, or None if it is none."""
    try:
        return json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError) as exc:
        logger.warning("cannot read the answer on stdin: %s", type(exc).__name__)
        return None


def _question(words: list[str]) -> tuple[str, str, int]:
    """Read <run-id> <interaction-id> <state-revision>, or refuse."""
    run_id, interaction_id, revision = words
    if not (revision.isascii() and revision.isdigit() and len(revision) < 10):
        text = "The state revision is a whole number."
        raise Refusal("usage", text)
    return run_id, interaction_id, int(revision)


def _stdin_bytes() -> bytes:
    """Return what stdin holds, or nothing if it cannot be read."""
    try:
        return sys.stdin.buffer.read()
    except OSError as exc:
        logger.warning("cannot read stdin: %s", type(exc).__name__)
        return b""


def run(
    name: str, argv: Sequence[str], install_root: Path, *,
    routes: Mapping[str, Route] | None, worker_command: Sequence[str] | None,
    console: dialogue.Console | None, config_dir: Path | None,
    clock: Callable[[], datetime] | None,
) -> dict[str, Any]:
    """Serve one of the answering commands.

    Raises:
        Refusal: If the command cannot be served.
    """
    words, claim = _parse(name, argv)
    ctx = operations.Context(
        install_root=install_root, store=run_control.open_store(install_root),
        routes=ROUTES if routes is None else routes, worker_command=worker_command,
        config_dir=config_dir or channel_proof.default_config_dir(), clock=clock or utc_now,
        environ=os.environ)
    try:
        return _served(ctx, name, words, claim, console)
    except (OSError, RunStoreCorrupt, RunRecordContended) as exc:
        logger.warning("'%s' could not read or write the run's records: %s", name, exc)
        text = f"The run's records could not be read or written: {exc}"
        raise Refusal("run_unreadable", text) from exc


def _served(
    ctx: operations.Context, name: str, words: list[str], claim: operations.Claim,
    console: dialogue.Console | None,
) -> dict[str, Any]:
    """Hand the parsed command to its operation."""
    if name == "answer":
        return dialogue.answer(ctx, console or dialogue.RealConsole())
    if name == "cancel":
        return operations.cancel(ctx, words[0], claim)
    if name == "relay":
        return relaying.relay(ctx, *_question(words), _stdin_bytes())
    return operations.submit(ctx, *_question(words), _stdin_object(), claim)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: relay. (#DK-900f-1-v)
# - 2026-12-25 [python-coder]: answer, submit and cancel. (#DK-900f-1)
# ====================================================================
