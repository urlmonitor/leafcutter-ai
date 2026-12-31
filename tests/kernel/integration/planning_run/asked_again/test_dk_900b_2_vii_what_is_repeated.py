"""DK-900b-2-vii: what is asked again and what is not, and what the repeat is told."""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace
from typing import Any, cast

import pytest
import yaml

from kernel.graphs.model_step import ModelStep, repeated_step
from kernel.standalone_agent.errors import OutputRejectedError, fail_output_rejected
from kernel.standalone_agent.families.planning import (
    family, guard, truth_checks, validators,
)
from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as support
from tests.kernel.integration.planning_run.asked_again import _stub as stub

DATASET = "mock-data/fern-and-fig/catalog.mock.json"
BEFORE_THE_DATASET_AUTHOR = [
    stub.reply(stub.TRIAGE),
    stub.reply(_answers.classification(_answers.MOCK_DATA_ONLY, stub.REQUEST)),
]


def _dataset(name: str, data: dict) -> dict:
    """The dataset author's answer with one file."""
    return stub.reply({"files": [name], "anomalies": []}, {name: json.dumps(data, indent=2)})


def _datasets(project) -> tuple[dict, dict]:
    """A second dataset of an entity that has one, and the stored dataset grown in place."""
    stored = json.loads((project.workspace / "docs/product-truth" / DATASET)
                        .read_text(encoding="utf-8"))
    second = {"id": "fern-and-fig/second", "component": stored["component"], "status": "active",
              "readiness": "draft", "version": 1,
              "entities": {"Plant": {"fields": {"id": "string"}, "records": []}}}
    grown = {**stored, "version": stored["version"] + 1}
    return (_dataset("mock-data/fern-and-fig/second.mock.json", second),
            _dataset(DATASET, grown))


def _drive_dataset(project, monkeypatch):
    return stub.drive(project, monkeypatch, list(_datasets(project)),
                      before=BEFORE_THE_DATASET_AUTHOR, step="author_mockdata")


def test_a_dataset_the_store_check_refuses_is_asked_for_once_more(project, monkeypatch):
    # covers: DK-900b-2-vii
    # angle: criterion
    calls = _drive_dataset(project, monkeypatch)

    outcome = support.start(project)

    assert len(calls) == 4
    told = calls[3]["input"].split("## refused_answer", 1)[1]
    assert "already has a canonical mock-data artifact" in told
    assert outcome.status == "waiting_human"
    assert outcome.gate.stage == "mockdata"


class _TooSlow:
    """A started checker that never answers."""

    def __enter__(self):
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def communicate(self, _data: bytes, timeout: float):
        raise subprocess.TimeoutExpired("validator", timeout)

    def kill(self) -> None:
        pass


def _cannot_start():
    raise OSError("no more processes")


@pytest.mark.parametrize("broken", [_cannot_start, _TooSlow], ids=["not-started", "time-limit"])
def test_a_checker_that_cannot_answer_is_not_asked_again(project, monkeypatch, broken):
    # covers: DK-900b-2-vii
    # angle: discrimination
    def popen(command, **kwargs):
        if command[-1] == "datasets":
            return broken()
        return subprocess.Popen(command, **kwargs)

    monkeypatch.setattr(validators, "subprocess", SimpleNamespace(
        Popen=popen, PIPE=subprocess.PIPE, TimeoutExpired=subprocess.TimeoutExpired))
    calls = _drive_dataset(project, monkeypatch)

    outcome = support.start(project)

    assert outcome.status == "failed"
    assert len(calls) == 3  # triage, classify and exactly one dataset call


def _repeat_of(check) -> object:
    """What follows a role's check that refuses: the repeat, or None."""
    with pytest.raises(OutputRejectedError) as refused:
        family._check_content(
            cast(Any, SimpleNamespace(check=check)), cast(Any, SimpleNamespace()), {})
    return repeated_step(ModelStep("s", ("request",), {}), {"request": "x"}, refused.value)


@pytest.mark.parametrize("script", [None, "raise SystemExit(3)", "print('nonsense')"],
                         ids=["missing", "exits-with-error", "no-readable-answer"])
def test_a_broken_checker_is_no_fault_of_the_files(tmp_path, script):
    # covers: DK-900b-2-vii
    # angle: discrimination
    path = tmp_path / "checker.py"
    if script:
        path.write_text(script, encoding="utf-8")

    assert _repeat_of(lambda _admitted, _files: validators.script_errors(
        tmp_path, path, [], {}, "datasets", fail_output_rejected)) is None


@pytest.mark.parametrize("record_id", [5, None])
def test_a_record_of_the_wrong_shape_is_refused_and_asked_again(project, monkeypatch, record_id):
    # covers: DK-900b-2-vii
    # angle: failure
    calls = stub.drive(
        project, monkeypatch, [stub.answer(stub.record(record_id, "L1")), stub.good()])

    outcome = support.start(project)

    assert len(calls) == 4
    assert "the id does not fit a level L1 record" in calls[3]["input"]
    assert outcome.status == "waiting_human"


def _told(project, monkeypatch, first: dict) -> str:
    """What the product owner is told after its first answer."""
    calls = stub.drive(project, monkeypatch, [first, stub.good()])
    support.start(project)
    assert len(calls) == 4
    return calls[3]["input"].split("## refused_answer", 1)[1]


def test_a_missing_parent_and_another_fault_are_both_told(project, monkeypatch):
    # covers: DK-900b-2-vii
    # angle: criterion
    told = _told(project, monkeypatch, stub.answer(
        stub.record("UXP-1000", "L0", bogus_field=1),
        stub.record("UXP-1001a", "L1", depends_on=[])))

    assert "bogus_field" in told
    assert "UXP-1001a must depend on its L0 UXP-1001" in told


def test_a_stored_id_and_another_fault_are_both_told(project, monkeypatch):
    # covers: DK-900b-2-vii
    # angle: criterion
    told = _told(project, monkeypatch, stub.answer(
        stub.record("UXP-920", "L0"), stub.record("UXP-1000", "L0", bogus_field=1)))

    assert "UXP-920 is already stored" in told
    assert "bogus_field" in told


def test_a_long_reason_is_shortened_and_hides_no_other(project, monkeypatch):
    # covers: DK-900b-2-vii
    # angle: boundary
    calls = stub.drive(project, monkeypatch, [stub.answer(
        stub.record("UXP-1000", "L0", **{"x" * 400000: 1}),
        stub.record("UXP-1001", "L2")), stub.good()])

    outcome = support.start(project)

    assert len(calls) == 4
    assert len(calls[3]["input"]) - len(calls[2]["input"]) < 10000
    told = calls[3]["input"].split("## refused_answer", 1)[1]
    assert "shortened" in told
    assert "UXP-1001.yaml: level L2" in told
    assert outcome.status == "waiting_human"


def test_many_long_reasons_stay_within_one_limit():
    # covers: DK-900b-2-vii
    # angle: boundary
    error = OutputRejectedError("refused")
    error.content_findings = "\n".join(f"record {n}: " + "y" * 900 for n in range(500))

    _step, state = repeated_step(ModelStep("s", ("request",), {}), {"request": "x"}, error)

    assert len(state["refused_answer"]) < 9000
    assert "shortened" in state["refused_answer"]


@pytest.mark.parametrize("covered", [5, [["UXP-1000"]]], ids=["number", "nested-list"])
def test_a_covered_by_that_is_no_list_of_ids_hides_no_other_reason(project, monkeypatch, covered):
    # covers: DK-900b-2-vii
    # angle: failure
    told = _told(project, monkeypatch, stub.answer(
        stub.record("UXP-1000", "L2"), stub.record("UXP-1001", "L0", covered_by=covered)))

    assert "UXP-1000.yaml: level L2" in told
    assert "UXP-1001.yaml claims what a new draft may not: covered_by" in told


@pytest.mark.parametrize("first, reason", [
    (stub.record(cast(Any, ["a"]), "L0"), "the id is not text"),
    (stub.record("UXP-1000", cast(Any, ["L0"])), "is not L0 or L1"),
], ids=["list-id", "list-level"])
def test_a_list_for_id_or_level_is_refused_and_asked_again(project, monkeypatch, first, reason):
    # covers: DK-900b-2-vii
    # angle: failure
    name = f"{first['id']}.yaml"
    answer = stub.reply({"files": [name], "anomalies": []},
                        {name: yaml.safe_dump(first, sort_keys=False)})

    assert reason in _told(project, monkeypatch, answer)


@pytest.mark.parametrize("check, facts", [
    (truth_checks.check_dataset, {"datasets": {}}),
    (truth_checks.check_flow, {"dataset": None, "mockups": {}, "ac_ids": []}),
], ids=["dataset", "flow"])
def test_every_store_check_finding_is_told(tmp_path, monkeypatch, check, facts):
    # covers: DK-900b-2-vii
    # angle: boundary
    findings = [f"flow checkout step s{n}: the handoff to the next step has no contract"
                for n in range(40)]
    monkeypatch.setattr(validators, "truth_errors", lambda *_args: findings)
    monkeypatch.setattr(guard, "check_named_paths", lambda *_args: None)  # reads the install
    admitted = SimpleNamespace(detail=SimpleNamespace(facts={
        **facts, "install_root": tmp_path, "sources": SimpleNamespace(workspace=tmp_path)}))

    with pytest.raises(OutputRejectedError) as refused:
        family._check_content(
            cast(Any, SimpleNamespace(check=check)), cast(Any, admitted), {})
    _step, state = repeated_step(ModelStep("s", ("request",), {}), {"request": "x"}, refused.value)

    assert all(finding in state["refused_answer"] for finding in findings)
