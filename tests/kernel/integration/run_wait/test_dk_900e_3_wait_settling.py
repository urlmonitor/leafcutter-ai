"""
MODULE: tests.kernel.integration.run_wait.test_dk_900e_3_wait_settling
GOAL: Tests of a wait that must look more than once: a recorded answer the run has not followed
    yet, and a run record that refuses to be read.
BUSINESS CONTEXT: DK-900e-3, DK-900e-5. A session told too early, or told nothing it can
    understand, has to start polling again.
ARCHITECTURE: The command surface runs in this process with a counted sleep (see _clock).

A run that was answered and never continued is reported with the field
`reason: {code: "answered_not_continued", text: ...}`.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from kernel.contracts.enums import RunStatus
from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.run_list._runs import answer, question, record
from tests.kernel.integration.run_wait._clock import Clock
from tests.kernel.integration.run_wait._support import DONE, PLAN, QID, Project
from tests.kernel.run_list_support import call, ok

_SETTLING_LOOKS = 15


def _answered_route_run(plant: Project) -> None:
    """Waiting for a person; the one question was answered after the record's last write."""
    record(plant.log_root, PLAN, "waiting_human", created=0, updated=10)
    question(plant.store, PLAN, QID, 9)
    answer(plant.store, PLAN, QID, 20, person=True)


def test_answered_run_that_is_never_continued_is_reported_after_fifteen_looks_with_why(
    plant: Project, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
):
    # covers: DK-900e-3
    # angle: boundary
    _answered_route_run(plant)
    clock = Clock(monkeypatch)
    wake = ok(["wait", PLAN], plant.install, capsys)
    assert len(clock.sleeps) == _SETTLING_LOOKS and max(clock.sleeps) <= 1.0
    assert (wake["run_id"], wake["status"]) == (PLAN, "waiting_human")
    assert wake["pending_interactions"] == [] and wake.get("where_to_answer") is None
    assert wake["reason"]["code"] == "answered_not_continued"
    text = wake["reason"]["text"].lower()
    assert "answered" in text and "not continued" in text


def test_answered_run_that_is_continued_is_not_reported_before_it_completes(
    plant: Project, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
):
    # covers: DK-900e-3
    # angle: discrimination
    _answered_route_run(plant)
    clock = Clock(monkeypatch)
    printed: list[str] = []
    for look in range(1, 21):
        clock.plan[look] = lambda: printed.append(capsys.readouterr().out)
    clock.plan[2] = lambda: plant.change(PLAN, status=RunStatus.RUNNING)
    clock.plan[20] = lambda: plant.change(PLAN, status=RunStatus.COMPLETED)
    wake = ok(["wait", PLAN], plant.install, capsys)
    assert len(clock.sleeps) == 20  # running is not a stop, however long it lasts
    assert "".join(printed) == ""
    assert (wake["run_id"], wake["status"]) == (PLAN, "completed")
    assert wake.get("reason") is None


def _completed_text(path_text: str) -> str:
    data = json.loads(path_text)
    data["status"] = RunStatus.COMPLETED.value
    return json.dumps(data)


def test_wait_survives_two_unreadable_looks_and_returns_the_completed_run(
    plant: Project, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
):
    # covers: DK-900e-3
    # angle: failure
    plant.run(PLAN)
    path = plant.store.run_dir(PLAN) / "run.json"
    good = _completed_text(path.read_text(encoding="utf-8"))
    path.write_text("{ half", encoding="utf-8")
    clock = Clock(monkeypatch)
    clock.plan[2] = lambda: path.write_text(good, encoding="utf-8")
    wake = ok(["wait", PLAN], plant.install, capsys)
    assert len(clock.sleeps) == 2
    assert (wake["run_id"], wake["status"]) == (PLAN, "completed")


@pytest.mark.parametrize("command", ["wait", "result"])
def test_run_that_stays_unreadable_is_refused_as_run_unreadable(
    plant: Project, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    command: str,
):
    # covers: DK-900e-3
    # covers: DK-900e-5
    # angle: failure
    plant.run(PLAN)
    (plant.store.run_dir(PLAN) / "run.json").write_text("{ half", encoding="utf-8")
    clock = Clock(monkeypatch)
    code, refused, _ = call([command, PLAN], plant.install, capsys)
    assert (code, refused["reason"]["code"]) == (2, "run_unreadable")
    if command == "wait":
        assert len(clock.sleeps) >= 2  # it looked again before it gave up


def test_result_survives_one_refused_read(
    plant: Project, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
):
    # covers: DK-900e-5
    # angle: failure
    plant.run(DONE, RunStatus.COMPLETED)
    original = FileRunStore.get_run
    reads: list[str] = []

    def refuse_once(store: FileRunStore, run_id: str) -> Any:
        reads.append(run_id)
        assert len(reads) < 50, "the result never ended"
        if len(reads) == 1:
            raise PermissionError("made-up: the file is being replaced")
        return original(store, run_id)

    monkeypatch.setattr(FileRunStore, "get_run", refuse_once)
    result = ok(["result", DONE], plant.install, capsys)
    assert len(reads) >= 2
    assert (result["run_id"], result["outcome"]) == (DONE, "completed")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Review findings on settling and unreadable records.
#   (#DK-900e-3) (#DK-900e-5)
# ====================================================================
