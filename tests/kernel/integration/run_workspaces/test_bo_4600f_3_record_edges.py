"""BO-4600f-3: recording a run's workspace keeps its branch and never fails or delays a start."""

from __future__ import annotations

import logging
import time

import pytest

from kernel.graphs import run_workspaces
from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.build_run.cancel._support import cancel_command
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.run_workspaces._maker import (
    LEAVES_A_CHILD,
    end_children,
    install_maker,
    write_maker,
)
from tests.kernel.run_list_support import ok

pytestmark = pytest.mark.shared_layout_reader

OLD = "ac/made-for-earlier-work"
def _answers_of(install, run_id, capsys) -> tuple[dict, dict]:
    (entry,) = ok(["list"], install, capsys)["runs"]
    return entry, ok(["status", run_id], install, capsys)


def test_the_run_keeps_the_branch_it_is_on_beside_the_one_the_workspace_was_made_for(
        project, monkeypatch, capsys):
    # covers: BO-4600f-3
    # angle: discrimination
    install_maker(project.install, project.workspace, slug="earlier-work", branch=OLD)
    sup.scenario(project, monkeypatch)

    assert sup.start(project).status == "waiting_human", project.record().failure

    for answer in _answers_of(project.install, sup.RUN_ID, capsys):
        assert answer["branch"] == sup.BRANCH
        assert [item["branch"] for item in answer["workspaces"]] == [OLD]


def test_a_build_run_refused_before_its_first_step_names_workspace_and_branch(
        build_install, tmp_path, monkeypatch, capsys):
    # covers: BO-4600f-3
    # angle: discrimination
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    made = build.make_project(build_install, tmp_path)
    on = build.git(made.workspace, "branch", "--show-current").strip()
    install_maker(made.install, made.workspace, slug="earlier-work", branch=OLD)
    build.scenario(made, monkeypatch)
    tracked = build.git(made.workspace, "ls-files").splitlines()[0]
    with (made.workspace / tracked).open("a", encoding="utf-8") as handle:
        handle.write("\nuncommitted\n")

    assert build.start(made).status == "failed"

    for answer in _answers_of(made.install, build.RUN_ID, capsys):
        assert answer["branch"] == on
        assert [item["branch"] for item in answer["workspaces"]] == [OLD]


def timed_locate(monkeypatch) -> list[float]:
    """Time each real `locate` of a start; the rest of the start is not under the limit."""
    real, took = run_workspaces.locate, []

    def timed(*args):
        began = time.monotonic()
        try:
            return real(*args)
        finally:
            took.append(time.monotonic() - began)

    monkeypatch.setattr(run_workspaces, "locate", timed)
    return took


@pytest.mark.parametrize("script, said", [
    pytest.param(None, "could not be asked", id="no-maker"),
    pytest.param("print('no json')", "could not be asked", id="no-json"),
    pytest.param("print('[1]')", "answered None", id="not-an-object"),
    pytest.param("print('[' * 200000)", "RecursionError", id="nested-too-deeply"),
    pytest.param("import time; time.sleep(60)", "no answer within 2 s", id="silent"),
    pytest.param(LEAVES_A_CHILD, "no answer within 2 s", id="child-holds-the-output"),
    pytest.param(
        'print(\'{"status": "refused", "code": "INCOMPLETE", "message": "partly made"}\')',
        "answered INCOMPLETE: partly made", id="neither-locate-nor-list-can-say"),
    pytest.param('print(\'{"status": "ok"}\')', "KeyError", id="ok-without-a-workspace"),
    pytest.param('print(\'{"status": "ok", "marker": {"state": "half-cleared"}}\')',
                 "HALF_CLEARED, and list does not name it", id="half-cleared-and-not-listed"),
])
def test_a_maker_that_cannot_say_neither_fails_nor_holds_up_the_start(
        project, monkeypatch, capsys, caplog, script, said):
    # covers: BO-4600f-3
    # angle: failure
    maker = project.install / "scripts" / "worktree.py"
    if script is None:
        maker.unlink()
    else:
        write_maker(project.install, script)
    monkeypatch.setattr(run_workspaces, "_LOCATE_SECONDS", 2)
    sup.scenario(project, monkeypatch)
    asked = timed_locate(monkeypatch)

    try:
        with caplog.at_level(logging.WARNING):
            outcome = sup.start(project)
    finally:
        end_children(project.install)

    assert outcome.status == "waiting_human", project.record().failure
    assert len(asked) == 1, "the start asks the maker once"
    assert asked[0] < 40, "the start waited for the maker or for what it left behind"
    assert project.record().workspaces is None
    assert "is not recorded" in caplog.text and said in caplog.text, caplog.text
    _, status = _answers_of(project.install, sup.RUN_ID, capsys)
    assert status["workspaces"] == [] and status["branch"] == sup.BRANCH


def test_a_recorded_workspace_that_was_removed_does_not_hold_up_a_cancel(
        project, monkeypatch, tmp_path, capsys):
    # covers: BO-4600f-3
    # angle: seam
    install_maker(project.install, project.workspace, slug="gone", branch=sup.BRANCH)
    sup.scenario(project, monkeypatch)
    assert sup.start(project).status == "waiting_human", project.record().failure
    assert project.record().workspaces
    project.workspace.rename(project.workspace.parent / "removed")

    code, answer = cancel_command(project.install, tmp_path / "config", sup.RUN_ID)

    assert code == 0, answer
    assert project.record().status.value == "cancelled"
