"""DK-900e-1-iii: a watching that cannot wake the run, a wake-up that fails, damaged files."""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from typing import Any

import pytest

from kernel.graphs import build_run, run_control
from kernel.graphs.build_run import api
from tests.kernel.integration.pr_watch import _support as sup

pytestmark = pytest.mark.shared_layout_reader


def _junk(folder: Any) -> None:
    for side in ("-wal", "-shm"):
        (folder / f"checkpoints.sqlite{side}").unlink(missing_ok=True)
    (folder / "checkpoints.sqlite").write_bytes(b"not a database" * 200)


def test_a_watcher_that_cannot_load_the_run_ends_and_frees_the_lock(waiting, monkeypatch):
    # covers: DK-900e-1-iii
    # angle: failure
    def unloadable(run_id: str, decision: Any, *, install_root: Any) -> None:
        message = "No module named 'langgraph'"
        raise ModuleNotFoundError(message)

    monkeypatch.setattr(api, "resume_build_run", unloadable)
    monkeypatch.setattr(build_run, "resume_build_run", unloadable)
    waiting.show(done=6)

    assert waiting.watch(sup.Looks(limit=3)), "it keeps the lock although it cannot wake the run"

    assert not waiting.held()
    assert (waiting.record().status.value, waiting.steps()) == ("waiting_host", [])
    assert "langgraph" in waiting.watch_json()["stopped"]


def test_a_watcher_whose_install_is_removed_ends_and_frees_the_lock(waiting, tmp_path):
    # covers: DK-900e-1-iii
    # angle: failure
    other = tmp_path / "other" / ".leafcutter"
    shutil.copytree(waiting.install, other, symlinks=True)
    looks = sup.Looks(lambda: shutil.rmtree(other.parent), None, limit=4)

    try:
        sup.watcher().watch(sup.RUN_ID, install_root=other, sleep=looks)
    except sup.StopWatching:
        pytest.fail("it keeps the lock although its install is gone")

    assert looks.seconds == [60] and not waiting.held()
    assert "gone" in waiting.watch_json()["stopped"]


def test_a_python_without_langgraph_starts_no_watcher_and_says_so(waiting, monkeypatch):
    # covers: DK-900e-1-iv
    # angle: failure
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *rest: None
                        if name == "langgraph" else real(name, *rest))
    started: list[str] = []
    monkeypatch.setattr(sup.watcher(), "start_watching",
                        lambda run_id, **_: started.append(run_id))

    watch = run_control.run_status(waiting.install, sup.RUN_ID)["watch"]

    assert started == []
    assert (watch["watched"], watch["started_again"]) == (False, False), watch
    assert "LangGraph" in watch["not_watched_reason"]


@pytest.mark.parametrize("checkpoint", ["damaged", "gone", "empty"])
def test_a_wake_up_that_fails_before_the_run_is_taken_up_is_recorded(waiting, checkpoint):
    # covers: DK-900e-1-iii
    # angle: failure
    waiting.show(done=6)
    _junk(waiting.run_dir)
    database = waiting.run_dir / "checkpoints.sqlite"
    if checkpoint == "gone":
        database.unlink()
    if checkpoint == "empty":
        database.write_bytes(b"")

    assert waiting.watch(sup.Looks(limit=3)), "it keeps trying without a trace"

    record = waiting.record()
    assert record.status.value == "failed"
    assert record.failure.code == "worker_failed"
    assert "checkpoint" in record.failure.remedy, record.failure.remedy
    assert database.is_file() is (checkpoint != "gone"), "a checkpoint was made anew"
    assert waiting.status()["failure"], "the status does not show the failure"


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows refuses to delete a folder whose watch-2.lock is open")
def test_a_run_folder_deleted_during_a_look_is_not_made_again(waiting, monkeypatch):
    # covers: DK-900e-1-iii
    # angle: boundary
    watcher = sup.watcher()
    real = watcher._event

    def deleted(*args: Any) -> Any:
        found = real(*args)
        shutil.rmtree(waiting.run_dir)
        return found

    monkeypatch.setattr(watcher, "_event", deleted)

    assert waiting.watch(sup.Looks(limit=3))

    assert not waiting.run_dir.exists()


@pytest.mark.parametrize("content", [
    {"unreadable": "x"}, {"unreadable": {"why": 1}}, {"last_look_at": 5},
    {"reported_commit": ["a"]}, [1]],
    ids=["unreadable-text", "unreadable-no-since", "look-number", "commit-list", "no-object"])
def test_a_watch_file_with_unexpected_content_counts_as_empty(waiting, content):
    # covers: DK-900e-1-iii
    # angle: boundary
    (waiting.run_dir / "watch.json").write_text(json.dumps(content), encoding="utf-8")
    waiting.show(unreadable=True)
    shown = waiting.status()["watch"]
    assert (shown["unreadable"], shown["last_look_at"]) == (None, None), shown

    waiting.watch(sup.Looks())

    assert waiting.watch_json()["unreadable"]["why"]
