"""DK-900f-2-iii: a cancel and the report of the merged pull request, from two processes."""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.planning_run.answer import _race

pytestmark = pytest.mark.shared_layout_reader


@pytest.mark.parametrize("order", ["cancel-first", "report-first"])
def test_cancel_and_the_merged_report_from_two_processes_accept_exactly_one(
        project, monkeypatch, tmp_path, order):
    # covers: DK-900f-2-iii
    # angle: discrimination
    sup.scenario(project, monkeypatch)
    assert sup.start(project).status == "waiting_host", project.record().failure
    event = sup.checks(6, merged=True)
    sup.tell_github(project, event)
    steps = project.nodes()
    gates, config, calls = tmp_path / "race", tmp_path / "config", tmp_path / "report-calls.jsonl"
    cancel = _race.Child(
        project.install, gates, "cancel", "cancel", sup.RUN_ID,
        _race.cancel_proof(config, sup.RUN_ID), str(config))
    report = _race.Child(
        project.install, gates, "report", "report", sup.RUN_ID, json.dumps(event), str(calls))

    if order == "cancel-first":
        cancelled, reported = _race.race(cancel, report)
    else:
        reported, cancelled = _race.race(report, cancel)

    record = project.record()
    assert [cancelled["exit"] == 0, reported["ok"]] == (
        [True, False] if order == "cancel-first" else [False, True]), (cancelled, reported)
    assert not calls.is_file(), "the report called a model"
    if order == "cancel-first":
        assert reported["type"] == "DecisionRefused" and "cancel" in reported["text"], reported
        assert record.status.value == "cancelled" and record.cancel.channel == "terminal"
        assert record.cancel.by and record.cancel.at
        assert project.nodes() == steps
        saved = _race.kept(project.log_root / "runs" / sup.RUN_ID)
        with pytest.raises(sup.graph().DecisionRefused):
            sup.graph().resume_build_run(sup.RUN_ID, event, install_root=project.install)
        assert _race.kept(project.log_root / "runs" / sup.RUN_ID) == saved
    else:
        assert cancelled["reason"]["code"] == "run_not_cancellable", cancelled
        assert "running" in cancelled["reason"]["text"], cancelled
        assert record.status.value == "completed" and record.cancel is None, record.failure
        assert project.nodes() == [*steps, "watch_merge"]
