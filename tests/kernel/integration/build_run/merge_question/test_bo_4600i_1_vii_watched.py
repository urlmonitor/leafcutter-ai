"""BO-4600i-1-vii: whatever happens around the watching, finished checks end in a question."""

from __future__ import annotations

import importlib
import json
from typing import Any

import pytest

from tests.kernel.integration.build_run.merge_question import _support as mq
from tests.kernel.integration.pr_watch import _support as pw

pytestmark = [pytest.mark.shared_layout_reader, mq.LINUX_ONLY]

GONE: dict[str, dict[str, Any]] = {
    "github": {"unreadable": True},
    "only-the-checks": {"faults": {"check-runs": "missing"}},
}


@pytest.mark.parametrize("gone", GONE)
def test_a_read_that_fails_inside_the_woken_run_is_tried_again_and_asks_once(
    gone, started, monkeypatch,
):
    # covers: BO-4600i-1-vii
    # angle: failure
    run = started()
    run.show_checks(len(run.required))
    watcher = importlib.import_module("kernel.graphs.pr_watch.watcher")
    real = watcher._event
    reported: list[Any] = []

    def seen_then_gone(*args: Any) -> Any:
        """The watcher reads well; what comes after it does not, until it is mended."""
        found = real(*args)
        if found[0] and not reported:
            reported.append(found[0])
            run.github.change(**GONE[gone])
        return found

    monkeypatch.setattr(watcher, "_event", seen_then_gone)

    def mend() -> None:
        assert reported, "the watcher did not report the finished checks"
        assert run.listed() == [], "asked although GitHub could not be read"
        assert run.record().status.value == "waiting_host", run.record().failure
        run.assert_nothing_merged()
        run.github.change(unreadable=False, faults={})

    looks = pw.Looks(mend, limit=4)
    try:
        watcher.watch(run.run_id, install_root=run.project.install, sleep=looks)
    except pw.StopWatching:
        if looks.failed is not None:
            raise looks.failed from None
        pytest.fail(f"no later look asked; the run is left {run.record().status.value}")
    watcher.watch(run.run_id, install_root=run.project.install, sleep=pw.Looks())

    assert run.record().status.value == "waiting_human", run.why()
    (asked,) = run.listed()
    assert mq.QUESTION in asked["question"], asked["question"]
    assert run.node_ids().count("open_gate_merge") == 1
    run.assert_nothing_merged()


def _quiet(run: mq.MergeRun) -> None:
    """End the run's own processes, a detached watching included, so this process can watch."""
    folders = (run.project.log_root, run.project.install)

    def gone() -> bool:
        pw.kill_folders(*folders)
        return not pw.processes_of(*folders)

    pw.until(gone, "the processes of the run to end")


def _watch(run: mq.MergeRun, looks: pw.Looks) -> None:
    """Watch in this process until the watching ends by itself; fail if it never does."""
    watcher = importlib.import_module("kernel.graphs.pr_watch.watcher")
    try:
        watcher.watch(run.run_id, install_root=run.project.install, sleep=looks)
    except pw.StopWatching:
        if looks.failed is not None:
            raise looks.failed from None
        pytest.fail(f"no look asked; the run is left {run.record().status.value}")


def _asks_once(run: mq.MergeRun, rounds: int = 1) -> str:
    assert run.record().status.value == "waiting_human", run.why()
    (asked,) = run.listed()
    assert mq.QUESTION in asked["question"], asked["question"]
    assert run.node_ids().count("open_gate_merge") == rounds
    run.assert_nothing_merged()
    return asked["question"]


def test_a_run_left_waiting_with_its_head_noted_as_reported_is_asked_at_the_next_look(started):
    # covers: BO-4600i-1-vii
    # angle: real_artifact
    run = started()
    run.show_checks(len(run.required))
    noted = {"reported_commit": run.github.pull(mq.NUMBER)["head"],
             "last_look_at": "2026-12-28T06:00:00+00:00"}
    (run.run_dir() / "watch.json").write_text(json.dumps(noted), encoding="utf-8")

    _watch(run, pw.Looks(None, limit=3))

    _asks_once(run)


@pytest.mark.parametrize("done", [3, 6], ids=["closed-while-checks-run", "closed-after-them"])
def test_a_request_closed_and_reopened_at_the_same_head_is_asked_about_again(
    done, started, monkeypatch,
):
    # covers: BO-4600i-1-vii
    # angle: failure
    run = started()
    run.show_checks(done)
    run.github.closed_elsewhere(mq.NUMBER)
    watcher = importlib.import_module("kernel.graphs.pr_watch.watcher")
    real = watcher._event
    closed: list[Any] = []

    def reopened_before_the_run_reads(*args: Any) -> Any:
        found = real(*args)
        if found[0] and found[0].get("closed") and not closed:
            closed.append(found[0])
            run.github.reopened(mq.NUMBER)
        return found

    monkeypatch.setattr(watcher, "_event", reopened_before_the_run_reads)

    def checks_finish() -> None:
        assert closed, "the watcher did not report the close"
        run.show_checks(len(run.required))

    _watch(run, pw.Looks(checks_finish, limit=4))

    _asks_once(run)


def test_after_a_push_the_run_waits_for_the_checks_of_the_new_commit_and_then_asks(started):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = started()
    first = run.ask().interaction_id
    run.github.push_commit(mq.NUMBER)
    head = run.github.pull(mq.NUMBER)["head"]
    run.show_checks(3)

    status = run.decide("merge")

    assert status == "waiting_host", (status, run.why())
    assert run.listed() == [], "asked while the checks of the new commit still run"
    run.assert_nothing_merged()
    _quiet(run)

    def finish() -> None:
        assert run.record().status.value == "waiting_host", run.why()
        assert run.listed() == []
        run.show_checks(len(run.required))

    _watch(run, pw.Looks(finish, limit=4))

    text = _asks_once(run, rounds=2)
    assert head[:12] in text, text
    assert run.listed()[0]["interaction_id"] != first
