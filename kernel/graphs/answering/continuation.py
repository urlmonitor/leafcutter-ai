"""
MODULE: kernel.graphs.answering.continuation
GOAL: Find how a route continues an answered run, and do it inside the run's own process.
BUSINESS CONTEXT: DK-900f-1 / DK-900a-2. The same run goes on with the recorded answer; the
    answering command takes no part in its steps.
ARCHITECTURE: A route's answer entry is (check, resume). check(run_id, response, *,
    install_root) refuses with ValueError before anything is recorded; resume(run_id, answer, *,
    install_root) gets the recorded submission, finds the run already `running` and never writes
    the ledger; it raises RunHeld when another process drives the run. The route's module is imported by load_answer() alone.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any, Protocol

from kernel.graphs.routes import Route
from kernel.persistence.fsutil import file_lock
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

_LOCK_SECONDS = 5


class RouteCannotContinue(LookupError):
    """This install cannot continue a run of this route with an answer."""

    def __init__(self, name: str | None) -> None:
        """Name the route."""
        super().__init__(f"the route '{name}' of this run cannot take an answer in this install")


class AnswerNotRecorded(LookupError):
    """The worker was told to continue with an answer the ledger does not hold."""

    def __init__(self, run_id: str, interaction_id: str) -> None:
        """Name the run and the interaction."""
        super().__init__(f"run {run_id} has no recorded answer for {interaction_id}")


class RunHeld(ValueError):
    """Another process drives the run: nothing failed, and this one has nothing to do."""


class _Driven(Protocol):
    """What holding a run needs of a route's environment."""

    @property
    def run_id(self) -> str: ...

    @property
    def run_dir(self) -> Path: ...


@contextmanager
def driving(env: _Driven, refusal: type[ValueError]) -> Iterator[None]:
    """Hold the run for this process; refuse while another one drives it.

    One process drives a run at a time (<run>/drive.lock).
    """
    env.run_dir.mkdir(parents=True, exist_ok=True)
    with ExitStack() as held:
        try:  # only the lock: a time-out inside the drive is a failure of the drive
            held.enter_context(file_lock(env.run_dir / "drive.lock", timeout=_LOCK_SECONDS))
        except TimeoutError as exc:
            logger.warning("run %s is being driven: %s", env.run_id, exc)
            message = f"run {env.run_id} is being driven by another process"
            raise refusal(message) from exc
        yield


def answer_entry(
    registry: Mapping[str, Route], name: str | None
) -> tuple[Callable[..., Any], Callable[..., Any]]:
    """Return (check, resume) of a route.

    Raises:
        RouteCannotContinue: If the route is unknown, declares no answer entry or its module
            is not installed.
    """
    route = registry.get(name) if name else None
    if route is None or route.load_answer is None:
        raise RouteCannotContinue(name)
    try:
        return route.load_answer()
    except ImportError as exc:
        logger.warning("route %s cannot take an answer: %s", name, exc)
        raise RouteCannotContinue(name) from exc


def resume_run(
    registry: Mapping[str, Route], store: FileRunStore, run_id: str, interaction_id: str,
    install_root: Path,
) -> None:
    """Continue one run with the answer recorded for one of its interactions."""
    record = store.get_run(run_id)
    if record.cancel is not None:
        logger.warning("run %s was cancelled; it is not continued", run_id)
        return
    entry = store.get_submission(run_id, interaction_id)
    if entry is None:
        raise AnswerNotRecorded(run_id, interaction_id)
    _, resume = answer_entry(registry, record.route)
    resume(run_id, entry.submission.model_dump(mode="json"), install_root=install_root)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Answer entry of a route and the worker's continuation. (#DK-900f-1)
# - 2026-12-25 [python-coder]: A held run is its own refusal, not a failure. (#DK-900d-2)
# - 2026-12-25 [python-coder]: The run lock moved here, shared by both routes. (#DK-900f-1)
# ====================================================================
