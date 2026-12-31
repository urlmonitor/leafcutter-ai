"""
MODULE: kernel.graphs.pr_watch.watcher
GOAL: Watch the pull request of one waiting build run and wake the run once its required checks
    have finished, or it was merged or closed.
BUSINESS CONTEXT: DK-900e-1-iii. Nobody else tells a waiting run; the watching calls no model
    and only reads from GitHub.
ARCHITECTURE: One detached process per run, held to that by an OS lock on <run>/watch-2.lock
    (never a process id). A process started before the merge question holds watch.lock, keeps its
    old code and never tells a commit again, so it must not keep the present watching out: the
    two may run side by side (process.lock lets one wake the run, each writes watch.json whole). It reads run.json, never the checkpoint; watch.json holds the last
    look, the commit of the last news the run took and since when GitHub cannot be read or the
    wake-up fails; watch.log is its output. Nothing in it keeps a waiting run from being told: a
    run that took finished checks up asks about the merge and no longer waits, so one that
    waits (again) has news to get. The run is woken only through resume_build_run, in this
    process (kernel.graphs.pr_watch.wake). A watching whose own process cannot wake the run (no
    LangGraph, install gone, code loaded broken) notes why and ends, which frees the lock for a
    working one. Importing this module loads no LangGraph.
"""

from __future__ import annotations

from contextlib import ExitStack
import importlib.util
import json
import logging
from pathlib import Path
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any

from kernel.contracts.base import utc_now
from kernel.graphs import run_control, runtime
from kernel.graphs.pr_watch import pull_request, reported, settings
from kernel.graphs.pr_watch.wake import CannotWake, awaited, wake
from kernel.graphs.resuming import launch
from kernel.persistence.base import RunNotFound
from kernel.persistence.fsutil import atomic_write_bytes, file_lock
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

#: Renamed when a watching still running from an earlier install must not count as watching.
LOCK_FILE = "watch-2.lock"
_STATE_FILE = "watch.json"
_LOG_FILE = "watch.log"
#: list and status take the lock for a moment, and an older watching may just be ending.
_LOCK_SECONDS = 5
_KERNEL_ROOT = Path(__file__).resolve().parents[3]
_BOOTSTRAP = (
    "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
    "from kernel.graphs.pr_watch.watcher import main; "
    "sys.exit(main(sys.argv[3:], install_root=Path(sys.argv[2])))")


def _expected(state: object) -> bool:
    """Say whether watch.json holds what the watching writes."""
    if not isinstance(state, dict):
        return False
    texts = ("last_look_at", "reported_commit", "setting_problem", "stopped")
    if not all(isinstance(state.get(key), str | None) for key in texts):
        return False
    return all(
        state.get(name) is None or (isinstance(state[name], dict) and all(
            isinstance(state[name].get(key), str) for key in ("since", "why")))
        for name in ("unreadable", "wake_failed"))


def read_state(run_dir: Path) -> dict[str, Any]:
    """Return what watch.json holds; empty when there is none, or it cannot be read or used."""
    try:
        saved = json.loads((run_dir / _STATE_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        logger.warning("cannot read %s in %s: %s", _STATE_FILE, run_dir, exc)
        return {}
    if _expected(saved):
        return saved
    logger.warning("%s in %s has unexpected content and counts as empty", _STATE_FILE, run_dir)
    return {}


def _write_state(run_dir: Path, state: dict[str, Any]) -> None:
    """Keep the state; a write that fails is logged and tried again at the next look.

    A run folder that was deleted is not made again.
    """
    if not run_dir.is_dir():
        return
    try:
        atomic_write_bytes(run_dir / _STATE_FILE, json.dumps(state, indent=2).encode("utf-8"))
    except OSError as exc:
        logger.warning("cannot write %s in %s: %s", _STATE_FILE, run_dir, exc)


def missing_langgraph() -> str | None:
    """Return why this Python cannot run a graph, or None; nothing of LangGraph is imported."""
    found = importlib.util.find_spec("langgraph")
    places = list(found.submodule_search_locations or []) if found else []
    for part in ("graph", "checkpoint/sqlite"):
        if not any((Path(place) / part).is_dir() for place in places):
            return f"this Python ({sys.executable}) has no LangGraph, so it cannot wake the run"
    return None


def _cannot_wake(install: Path) -> str | None:
    """Return why this process can never wake a run, or None."""
    needed = (Path(sys.executable), _KERNEL_ROOT / "kernel" / "graphs" / "build_run" / "api.py",
              install / "scripts" / "open_pr_config.py",
              install / "scripts" / "knowledge" / "sink_resolution.py")
    gone = next((path for path in needed if not path.is_file()), None)
    if gone is not None:
        return f"{gone} is gone, so this watching cannot wake the run"
    return missing_langgraph()


def _event(
    store: FileRunStore, run_id: str, install: Path, timeout_seconds: float | None,
) -> tuple[dict[str, Any] | None, str]:
    """Look at GitHub once; return the event to wake the run with (or None) and the commit.

    Raises:
        PullRequestUnreadable: If GitHub or the settings cannot be read.
    """
    push = runtime.completed_step(store, run_id, "push")
    opened = (push.output if push else None) or {}
    reader = pull_request.Reader(
        account=settings.delivery_account(install),
        timeout_seconds=timeout_seconds or pull_request.CALL_TIMEOUT_SECONDS)
    ref = pull_request.ref_of(opened.get("pr_url"))
    found = reader.pull_request(ref)
    done, total = reported.count(reader, ref, found)
    if found.state == "open" and done < total:
        return None, found.head_sha
    event = {"event": "checks", "checks_done": done, "checks_total": total,
             "merged": found.state == "merged", "closed": found.state == "closed"}
    if opened.get("pr_number") is not None:
        event["pr_number"] = opened["pr_number"]
    return event, found.head_sha


def _noted(before: object, why: str, now: str) -> dict[str, str]:
    """Return {since, why} of a problem, keeping the time it was first met."""
    since = before.get("since") if isinstance(before, dict) else None
    return {"since": since or now, "why": why}


def _look(
    store: FileRunStore, run_id: str, install: Path, state: dict[str, Any],
    timeout_seconds: float | None,
) -> None:
    """One look: note how GitHub could be read, and wake the run if there is news.

    Raises:
        CannotWake: If this process cannot wake the run.
    """
    run_dir = store.run_dir(run_id)
    reason = _cannot_wake(install)
    if reason:
        raise CannotWake(reason)
    now = utc_now().isoformat()
    state["last_look_at"] = now
    event, head = None, ""
    try:
        event, head = _event(store, run_id, install, timeout_seconds)
        state["unreadable"] = None
    except (pull_request.PullRequestUnreadable, OSError, ValueError) as exc:
        logger.warning("run %s keeps waiting, GitHub cannot be read: %s", run_id, exc)
        state["unreadable"] = _noted(state.get("unreadable"), str(exc), now)
    if event is None and state["unreadable"] is None:
        state["wake_failed"] = None  # nothing to wake the run for
    _write_state(run_dir, state)
    if event is None:
        return
    taken, why = wake(store, run_id, event, install)
    if taken:
        state["reported_commit"], state["wake_failed"] = head, None
    elif why:
        state["wake_failed"] = _noted(state.get("wake_failed"), why, now)
    _write_state(run_dir, state)


def watch(
    run_id: str, *, install_root: Path, interval_seconds: float | None = None,
    call_timeout_seconds: float | None = None, sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Watch the run's pull request in this process until the run no longer waits for it.

    Returns at once, without looking, when another process already watches the run.

    Args:
        run_id: The build run.
        install_root: The deployed .leafcutter install root.
        interval_seconds: Seconds between two looks; the project's setting when None.
        call_timeout_seconds: Time limit of each call to GitHub.
        sleep: Called once between two looks, with the interval.

    Raises:
        Refusal: If the run root cannot be resolved.
    """
    install = Path(install_root).resolve()
    store = run_control.open_store(install)
    run_dir = store.run_dir(run_id)
    if not run_dir.is_dir():
        logger.warning("there is no run %s to watch", run_id)
        return
    with ExitStack() as held:
        try:
            held.enter_context(file_lock(run_dir / LOCK_FILE, timeout=_LOCK_SECONDS))
        except TimeoutError as exc:
            logger.info("run %s is already watched: %s", run_id, exc)
            return
        interval, problem = ((interval_seconds, None) if interval_seconds is not None
                             else settings.checks_interval(install))
        state = read_state(run_dir)
        state["setting_problem"] = problem
        state.pop("stopped", None)
        while True:
            try:
                if awaited(run_dir, store.get_run(run_id)):
                    _look(store, run_id, install, state, call_timeout_seconds)
                if not awaited(run_dir, store.get_run(run_id)):
                    logger.info("run %s no longer waits for its pull request", run_id)
                    return
            except CannotWake as exc:
                logger.warning("the watching of run %s ends: %s", run_id, exc)
                failed = _noted(state.get("wake_failed"), str(exc), utc_now().isoformat())
                _write_state(run_dir, {**state, "stopped": str(exc), "wake_failed": failed})
                return
            except RunNotFound as exc:
                logger.warning("run %s is gone, the watching ends: %s", run_id, exc)
                return
            except (OSError, ValueError) as exc:
                logger.warning("run %s cannot be read, trying again: %s", run_id, exc)
            sleep(interval)


def start_watching(
    run_id: str, *, install_root: Path, interval_seconds: float | None = None,
    call_timeout_seconds: float | None = None, run_dir: Path | None = None,
) -> None:
    """Start the detached process that watches the run; LOCK_FILE leaves only one.

    A caller that already holds the run's folder passes it, which spares the location query.

    Raises:
        Refusal: If the run root cannot be resolved.
        OSError: If the log cannot be opened or the process cannot be started.
    """
    install = Path(install_root).resolve()
    run_dir = run_dir or run_control.open_store(install).run_dir(run_id)
    line = [sys.executable, "-I", "-B", "-u", "-X", "utf8", "-c", _BOOTSTRAP, str(_KERNEL_ROOT),
            str(install), run_id,
            *("" if value is None else str(value)
              for value in (interval_seconds, call_timeout_seconds))]
    launch.spawn_detached(line, run_dir / _LOG_FILE, run_dir)


def start_for_waiting_run(run_id: str, *, install_root: Path) -> None:
    """Start the watching if the run now waits for its pull request; a failure is only logged.

    The next `list` or `status` shows such a run as not watched and tries again.
    """
    try:
        store = run_control.open_store(install_root)
        if awaited(store.run_dir(run_id), store.get_run(run_id)):
            start_watching(run_id, install_root=install_root)
    except (run_control.Refusal, OSError, ValueError, LookupError,
            subprocess.SubprocessError) as exc:
        logger.warning("the watching of run %s is not started: %s", run_id, exc)


def main(args: list[str], *, install_root: Path) -> int:
    """Be the watching process of one run: run id, interval and call limit (empty: default)."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run_id, interval, limit = args
    try:
        watch(run_id, install_root=install_root,
              interval_seconds=float(interval) if interval else None,
              call_timeout_seconds=float(limit) if limit else None)
    except (run_control.Refusal, OSError, ValueError):
        logger.exception("run %s cannot be watched", run_id)
        return 1
    return 0


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [frontend-coder]: A signed-off run is not watched. (#BO-4600f-5)
# - 2026-12-26 [python-coder]: One detached watching per waiting build run. (#DK-900e-1-iii)
# - 2026-12-26 [python-coder]: A watching that could not wake the run kept the lock; a wake-up
#   that failed early left no trace; a damaged watch.json crashed it. (#DK-900e-1-iii)
# - 2026-12-27 [python-coder]: The wake-up moved to kernel.graphs.pr_watch.wake. (#DK-900e-1-iii)
# - 2026-12-28 [python-coder]: A commit once reported was never reported again, also when the
#   run had not asked about it (an older install, a reopened pull request, checks run again).
#   (#BO-4600i-1-vii)
# - 2026-12-28 [python-coder]: A watching left running from the earlier install kept a new one
#   from starting. (#BO-4600i-1-vii)
# ====================================================================
