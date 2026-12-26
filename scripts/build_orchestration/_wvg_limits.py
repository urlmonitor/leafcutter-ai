"""
MODULE: scripts/build_orchestration/_wvg_limits.py
GOAL: The wrong-version gate's ONE overall time limit: the deadline its inner steps inherit, what
    each inner test run may still use, and the facts (step, wrong version, test file, rows) of the
    place where the limit was reached (TQ-500g-1-xxiv).
BUSINESS CONTEXT: Each inner step used to get 3600 seconds of its own, so a gate could run for four
    hours, and one test file was cut at 330 seconds although time was left.
ARCHITECTURE: ``finish`` sets the deadline once, as an absolute time in the environment; every inner
    limit is the smaller of its own rule and what is left. Without that value (a step run alone,
    scripts/evals calling ``run_runner``) today's limits stay. The facts are kept in memory and, when
    ``finish`` named a state file, written there so that it can still answer for a silent step.
    Standard library only.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

_LOG = logging.getLogger("wrong_version_gate")
DEFAULT_LIMIT_SECONDS = 3600
DEADLINE_ENV = "LEAFCUTTER_GATE_DEADLINE"
STATE_ENV = "LEAFCUTTER_GATE_STATE_FILE"
GATE_ENV = (DEADLINE_ENV, STATE_ENV)  # never handed on to a test run
_OVERRIDE_ENV = "LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS"
_SLACK_SECONDS = 0.5  # a wait that ended this close to the deadline ended because of it
_FACT_KEYS = ("step", "wrong_version", "number", "of", "test_file", "rows")
_LOCK = threading.Lock()


@dataclass
class _State:
    """This process's rules and facts."""

    whole: bool = False  # the sweep and the run on the code as written may use all that is left
    floor: float = 0.0  # twice the time the run on the code as written took
    reserve: float = 0.0  # kept free for putting the test database back
    cut: dict | None = None
    facts: dict = field(default_factory=dict)


_STATE = _State()


def reset() -> None:
    """Forget the rules and facts of an earlier run in this process."""
    global _STATE  # noqa: PLW0603 -- one run at a time per process
    _STATE = _State()


def remaining() -> float | None:
    """Seconds left until the deadline, less the reserve; ``None`` when no deadline was set."""
    value = os.environ.get(DEADLINE_ENV)
    if not value:
        return None
    try:
        return float(value) - time.time() - _STATE.reserve
    except ValueError as exc:
        _LOG.warning("the deadline %r is not a time and is ignored: %s", value, exc)
        return None


def cut(own: float, at_least: float = 0.0) -> float:
    """The smaller of *own* and what is left (never below *at_least*)."""
    left = remaining()
    return own if left is None else min(own, max(left, at_least))


def _override() -> bool:
    """True when the operator's per-run limit is set to a positive number."""
    try:
        return float(os.environ.get(_OVERRIDE_ENV) or 0) > 0
    except ValueError as exc:
        _LOG.warning("%s is not a number and is ignored: %s", _OVERRIDE_ENV, exc)
        return False


def run_budget(own: float) -> float:
    """The limit of one test run whose own rule gives *own* seconds; zero or less: do not start it."""
    left = remaining()
    if left is None:
        return own
    if _override():  # the operator's per-run limit replaces every rule, never the deadline
        return min(own, left)
    return left if _STATE.whole else min(max(own, _STATE.floor), left)


@contextlib.contextmanager
def whole_of_what_is_left() -> Iterator[None]:
    """Runs inside may use all that is left."""
    before, _STATE.whole = _STATE.whole, True
    try:
        yield
    finally:
        _STATE.whole = before


@contextlib.contextmanager
def baseline() -> Iterator[None]:
    """The run on the code as written: all that is left, and its duration sets the later floor."""
    started = time.monotonic()
    with whole_of_what_is_left():
        yield
    _STATE.floor = 2 * (time.monotonic() - started)


@contextlib.contextmanager
def database_run(active: object, put_back_seconds: float) -> Iterator[None]:
    """A run that alters the test database is cut early enough for the put-back to fit."""
    if active:
        note(database=True)
        _STATE.reserve = put_back_seconds
    try:
        yield
    finally:
        _STATE.reserve = 0.0


def note(**facts: object) -> None:
    """Record facts about where the work is, also in the state file when there is one."""
    with _LOCK:
        _STATE.facts.update(facts)
        path = os.environ.get(STATE_ENV)
        if path:
            write_state(Path(path), _STATE.facts)


def write_state(path: Path, facts: dict) -> None:
    """Replace the state file with *facts* in one move."""
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        part.write_text(json.dumps(facts), encoding="utf-8")
        os.replace(part, path)
    except (OSError, TypeError, ValueError) as exc:
        _LOG.warning("the gate's state could not be written: %s", exc)


def read_state(path: Path) -> dict:
    """The facts last written to *path* (empty when unreadable)."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _LOG.warning("the gate's state could not be read: %s", exc)
        return {}


def timed_out_facts(facts: dict) -> dict:
    """The ``timed_out`` object of the gate's answer, from recorded *facts*."""
    out = {key: facts.get(key) for key in _FACT_KEYS}
    out["rows"] = list(out["rows"] or [])
    return out


def note_cut() -> dict | None:
    """The facts of the place where the deadline was reached (the first one wins), else ``None``."""
    left = remaining()
    if _STATE.cut is None and left is not None and left <= _SLACK_SECONDS:
        _STATE.cut = timed_out_facts(_STATE.facts)
    return _STATE.cut


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 23:44 [python-coder]: One overall deadline for the gate and its inner limits. (#fast-lane/TQ-500g-1-xxiv)
# ====================================================================
