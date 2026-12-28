"""DK-900e-1-iii: a passing problem at the wake-up leaves the run waiting and is tried again."""

from __future__ import annotations

import builtins
import errno
import sqlite3
from collections.abc import Callable
from typing import Any

import pytest

from kernel.graphs import build_run, run_control
from kernel.graphs.build_run import api
from kernel.graphs.build_run.request import DecisionRefused
from kernel.graphs.resuming import liveness
from kernel.persistence import run_store
from kernel.persistence.base import RunRecordContended
from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.pr_watch import _support as sup

pytestmark = pytest.mark.shared_layout_reader


def _once(monkeypatch: Any, owner: Any, name: str, error: BaseException,
          when: Callable[..., bool] = lambda *_: True) -> None:
    """Make `owner.name` raise `error` at its first call for which `when` holds."""
    real = getattr(owner, name)
    raised: list[bool] = []

    def failing(*args: Any, **kwargs: Any) -> Any:
        if not raised and when(*args):
            raised.append(True)
            raise error
        return real(*args, **kwargs)

    monkeypatch.setattr(owner, name, failing)


def _half_written_install_script(waiting: Any, monkeypatch: Any) -> Callable[[], None]:
    """Cut the location query off, as a rebuild of the install does, after GitHub was read."""
    query = waiting.install / "scripts" / "knowledge" / "sink_resolution.py"
    good = query.read_bytes()
    watcher = sup.watcher()
    real = watcher._event
    cut: list[bool] = []

    def event(*args: Any) -> Any:
        found = real(*args)
        if not cut:
            cut.append(True)
            query.write_bytes(good[:len(good) // 2] + b"\n(")
        return found

    monkeypatch.setattr(watcher, "_event", event)
    return lambda: query.write_bytes(good) and None


def _process_lock_held(waiting: Any, monkeypatch: Any) -> Callable[[], None]:
    """Hold process.lock, as a run process that is still ending does."""
    holder = sup.lock_taken_for(waiting.run_dir / liveness.PROCESS_LOCK, 600, lambda: None)
    holder.__enter__()
    left: list[bool] = []

    def repair() -> None:
        if not left:
            left.append(True)
            holder.__exit__(None, None, None)

    return repair


PASSING: dict[str, Callable[[Any, Any], Any]] = {
    "half-written-install-script": _half_written_install_script,
    "failed-write-of-run-json": lambda waiting, patch: _once(
        patch, run_store, "atomic_write_bytes", OSError(errno.ENOSPC, "No space left"),
        lambda path, *_: path.name == "run.json"),
    "checkpoint-database-held": lambda waiting, patch: _once(
        patch, api, "snapshot", sqlite3.OperationalError("database is locked")),
    "run-lock-busy": lambda waiting, patch: _once(
        patch, FileRunStore, "compare_and_update", TimeoutError("run.lock is busy")),
    "refusal-while-still-waiting": lambda waiting, patch: _once(
        patch, api, "_checks_event", DecisionRefused("the run does not wait for this")),
    "process-lock-held": _process_lock_held,
    "run-record-contended": lambda waiting, patch: _once(
        patch, api, "_take_up", RunRecordContended(sup.RUN_ID)),
    "lock-file-cannot-be-opened": lambda waiting, patch: _once(
        patch, liveness, "taking", PermissionError(errno.EACCES, "Access is denied"),
        lambda path, *_: path.name == liveness.PROCESS_LOCK),
}


@pytest.mark.parametrize("problem", PASSING)
def test_a_passing_problem_at_the_wake_up_keeps_the_run_waiting_and_is_tried_again(
        waiting, monkeypatch, problem):
    # covers: DK-900e-1-iii
    # angle: failure
    waiting.show(done=6)
    repair = PASSING[problem](waiting, monkeypatch)
    seen: list[Any] = []

    def meanwhile() -> None:
        if repair:
            repair()
        listed = sup.entry(run_control.list_runs(waiting.install))
        seen.append((waiting.record().status.value, len(waiting.steps()),
                     waiting.status()["watch"]["wake_failed"], listed["watch"]["wake_failed"]))

    try:
        waiting.watch(sup.Looks(meanwhile, None))
    finally:
        if repair:
            repair()

    status, steps, in_status, in_list = seen[0]
    assert (status, steps) == ("waiting_host", 0), waiting.record().failure
    assert in_status["why"] and in_status["since"] and in_status == in_list
    assert (waiting.record().status.value, len(waiting.steps())) == ("waiting_host", 1)
    assert waiting.status()["watch"]["wake_failed"] is None


def _broken_import(monkeypatch: Any) -> None:
    real = builtins.__import__

    def importing(name: str, *args: Any, **kwargs: Any) -> Any:
        fromlist = args[2] if len(args) > 2 else kwargs.get("fromlist")
        if name == "kernel.graphs" and "build_run" in (fromlist or ()):
            message = "'(' was never closed"
            raise SyntaxError(message)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", importing)


def _broken_late_module(monkeypatch: Any) -> None:
    def resume(run_id: str, decision: Any, *, install_root: Any) -> None:
        message = "'(' was never closed"
        raise SyntaxError(message)

    monkeypatch.setattr(api, "resume_build_run", resume)
    monkeypatch.setattr(build_run, "resume_build_run", resume)


@pytest.mark.parametrize("broken", [_broken_import, _broken_late_module],
                         ids=["at-the-load", "inside-the-wake-up"])
def test_code_that_is_loaded_broken_ends_the_watcher_and_a_new_one_wakes_the_run(
        waiting, broken):
    # covers: DK-900e-1-iii
    # angle: failure
    waiting.show(done=6)
    with pytest.MonkeyPatch.context() as patch:
        broken(patch)
        assert waiting.watch(sup.Looks(limit=3)), "it cannot recover and keeps the lock"

    shown = waiting.status()["watch"]
    assert not waiting.held()
    assert (waiting.record().status.value, waiting.steps()) == ("waiting_host", [])
    assert "never closed" in waiting.watch_json()["stopped"]
    assert "never closed" in shown["wake_failed"]["why"]

    waiting.watch(sup.Looks())

    assert len(waiting.steps()) == 1
    assert waiting.status()["watch"]["wake_failed"] is None
