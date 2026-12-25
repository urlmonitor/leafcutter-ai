"""DK-900b-1-ii: a failed red gate holds back the rest, redrafts once, then waits at a gate."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

REASON = "all_new_tests_green_at_baseline"
HELD_BACK = {node for node, _ in sup.ORDER[3:]}
_RUNS: dict = {}


def _waiting_run(install, tmp_path_factory, tests: str) -> sup.Project:
    """A run whose test writer proposes ``tests`` twice; shared by the tests that read it."""
    if (install, tests) not in _RUNS:
        with pytest.MonkeyPatch.context() as patch:
            patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
            project = sup.make_project(install, tmp_path_factory.mktemp(tests))
            sup.scenario(project, patch, tests=tests)
            sup.start(project)
        _RUNS[install, tests] = project
    project = _RUNS[install, tests]
    assert project.outcomes[-1].status == "waiting_human", (
        project.outcomes[-1].status, project.record().failure)
    return project


@pytest.fixture
def failed_red(install, tmp_path_factory) -> sup.Project:
    return _waiting_run(install, tmp_path_factory, "green")


def _real_gate(project: sup.Project) -> dict:
    """The fast lane's own red-baseline answer on the workspace as the run left it."""
    script = project.install / "scripts" / "build_orchestration" / "fast_lane.py"
    done = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(script), "verify_red_baseline", "--ac-ids",
         _answers.AC_ID, "--test-root", str(project.workspace), "--ac-root",
         str(project.workspace / "docs" / "acceptance-criteria")],
        capture_output=True, encoding="utf-8", cwd=project.workspace, timeout=600, check=False)
    assert done.returncode == 1, done.stdout + done.stderr
    return json.loads(done.stdout)


def _nodes(entries: list) -> list:
    return sorted(entry["nodeid"].rsplit("::", 1)[-1] for entry in entries)


@pytest.mark.parametrize("tests", ["green", "untagged"])
def test_red_gate_fails_with_all_new_tests_green_at_baseline_taken_unchanged(
        install, tmp_path_factory, tests):
    # covers: DK-900b-1-ii
    # angle: discrimination
    """Two different real answers, so a reason the run writes itself cannot match both."""
    project = _waiting_run(install, tmp_path_factory, tests)
    real = _real_gate(project)
    assert (real["reason"] == REASON) is (tests == "green"), real

    step = project.step("red_gate")

    assert (step.node_kind, step.model_called, step.outcome) == ("code", False, "failed")
    assert (step.output["gate_passed"], step.output["reason"]) == (False, real["reason"])
    for key in ("red", "green_at_baseline", "inconclusive"):
        assert _nodes(step.output[key]) == _nodes(real[key]), key
    if tests == "green":
        assert _nodes(step.output["green_at_baseline"]) == sorted(_answers.TEST_NAMES)
    assert project.record().failure.code == real["reason"]


def test_no_later_step_runs_after_a_failed_red_gate(failed_red):
    # covers: DK-900b-1-ii
    # angle: criterion
    assert not HELD_BACK & set(failed_red.nodes()), failed_red.nodes()
    assert [call["role"] for call in failed_red.calls] == ["test-writer"] * 2
    assert failed_red.step_calls() == [], "nothing was committed, caught up or pushed"
    assert sup.git(failed_red.workspace, "log", "--oneline").count("\n") == 1
    assert (failed_red.workspace / _answers.SOURCE_PATH).read_text(
        encoding="utf-8") == _answers.BEFORE
    assert list((failed_red.workspace / "changelogs").glob("*.md")) == []
    assert failed_red.requirement()["work_status"] != "done"


def test_test_writing_is_redrafted_exactly_once_with_the_gate_answer(failed_red):
    # covers: DK-900b-1-ii
    # angle: criterion
    order = [node for node in failed_red.nodes()
             if node in ("assemble_context", "write_failing_tests", "red_gate")]
    assert order == ["assemble_context", "write_failing_tests", "red_gate",
                     "write_failing_tests", "red_gate"]
    folder = failed_red.log_root / "runs" / sup.RUN_ID / "write_failing_tests"
    assert sorted(path.name for path in folder.iterdir()) == ["attempt-1", "attempt-2"]
    assert all((folder / f"attempt-{number}" / "result.json").is_file() for number in (1, 2))
    first, second = failed_red.calls
    assert REASON not in first["goal"]
    assert REASON in second["goal"] and _answers.TEST_NAMES[2] in second["goal"]
    assert "red_gate_answer" in failed_red.step("write_failing_tests").state_keys_read


def test_second_red_gate_failure_opens_the_failure_gate_and_keeps_the_run(failed_red):
    # covers: DK-900b-1-ii
    # angle: criterion
    record = failed_red.record()
    outcome = failed_red.outcomes[-1]

    assert record.status.value == "waiting_human"
    failure = record.failure
    assert (failure.node, failure.kind, failure.handling, failure.restartable) == (
        "red-gate", "output_rejected", "M2", False)
    assert (failure.code, failure.attempt) == (REASON, 2)
    answer = json.loads(failure.step_answer)
    assert (answer["gate_passed"], answer["reason"]) == (False, REASON)
    assert outcome.gate is not None and outcome.gate.stage == "red_gate"
    question = failed_red.store().load_interaction(sup.RUN_ID, outcome.gate.interaction_id)
    assert REASON in question.question


def test_red_gate_failure_gate_offers_exactly_retry_redraft_and_cancel(failed_red):
    # covers: DK-900b-1-ii
    # angle: discrimination
    gate = failed_red.outcomes[-1].gate
    question = failed_red.store().load_interaction(sup.RUN_ID, gate.interaction_id)

    assert sorted(gate.choices) == ["cancel", "redraft", "retry"]
    assert sorted(choice.id for choice in question.choices) == ["cancel", "redraft", "retry"]


def test_failed_red_gate_path_is_reachable_in_a_subprocess_run(project):
    # covers: DK-900b-1-ii
    # angle: reachability
    answered = sup.drive(project, "green", "start", str(project.workspace), sup.RUN_ID,
                         str(project.settings))

    assert answered == {
        "status": "waiting_human", "roles": ["test-writer"] * 2,
        "gate": {"stage": "red_gate", "choices": ["cancel", "redraft", "retry"]}}
    record = project.record()
    assert (record.status.value, record.failure.code) == ("waiting_human", REASON)
