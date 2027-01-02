"""DK-1300a-1: the small flow gets from the block what a real build run gets from its steps.

Each test drives a real build run first and gives the small flow the same drafts, answers and
returns. What is compared is what the two left behind: the records of the test steps, what the
test writer was told, the question, the tests in the workspace and the values handed on.
"""

# criterion: DK-1300a-1
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

import pytest

from kernel.graphs.build_run.author_steps import for_the_test_block
from kernel.graphs.test_block.state import BlockInput
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.review_return import _runs as rv
from tests.kernel.integration.build_run.test_block import _small_flow as small
from tests.kernel.integration.build_run.test_block._small_flow import GREEN, RED, reds
from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_v_three_returns import (
    BROKEN,
    BROKEN2,
)

pytestmark = pytest.mark.shared_layout_reader

TEST_STEPS = ("write_failing_tests", "red_gate", "open_gate_red_gate", "gate_red_gate")
HANDED_ON = ("test_files", "test_attempt", "red_runs", "red_gate_answer", "tests_back")


def _with(text: str, path: Path, instead: str) -> str:
    """A JSON text with another folder, also where a Windows path was quoted once or twice more."""
    found, put = str(path), instead
    spelled = [(found, put)]
    for _ in range(3):
        found, put = (json.dumps(name)[1:-1] for name in (found, put))
        spelled.append((found, put))
    for old, new in reversed(spelled):
        text = text.replace(old, new)
    return text


def _same(project: sup.Project, value: Any) -> Any:
    """A value without what differs between any two runs: the folders and the seconds."""
    text = _with(json.dumps(value, ensure_ascii=False, default=str), project.workspace.parent,
                 "<base>")
    return json.loads(re.sub(r"\bin \d+\.\d+s\b", "in <seconds>", text))


def _left_behind(project: sup.Project, values: dict[str, Any]) -> dict[str, Any]:
    """Everything the test steps of a run left behind."""
    records = [step for step in project.steps() if step.node_id in TEST_STEPS]
    numbers = [step.requested_attempt for step in records if step.node_id == "open_gate_red_gate"]
    return _same(project, {
        "records": [
            (step.node_id, step.node_kind, step.outcome, step.requested_attempt,
             step.model_called, step.state_keys_read,
             step.output if step.node_kind == "code" else None) for step in records],
        "assignments": [call for call in project.calls if call["role"] == "test-writer"],
        "questions": [project.store().load_interaction(
            sup.RUN_ID, _question_id(number)).model_dump(
                mode="json", exclude={"created_at", "updated_at"}) for number in numbers],
        "tests": (project.workspace / _answers.TEST_PATH).read_text(encoding="utf-8"),
        "handed on": {name: values.get(name) for name in HANDED_ON}})


def _question_id(number: int) -> str:
    from kernel.contracts.base import sha256_hex

    return f"int-{sha256_hex(f'{sup.RUN_ID}:gate_red_gate:{number}')[:16]}"


def _built(install: Any, base: Any, patch: pytest.MonkeyPatch, drafts: list[str],
           *answers: str) -> tuple[sup.Project, dict[str, Any], dict[str, Any]]:
    """A real build run with these drafts: its project, last state and first failure."""
    project = sup.make_project(install, base)
    sup.scenario(project, patch)
    small.author(patch, drafts)
    outcome = sup.start(project)
    failure = project.record().failure
    for action in answers:
        assert outcome.status == "waiting_human", project.record().failure
        outcome = sup.graph().resume_build_run(
            sup.RUN_ID, {"gate_id": small.QUESTION, "action": action}, install_root=install)
    assert outcome.status == "waiting_host", project.record().failure
    state = dict(sup.graph().read_build_state(sup.RUN_ID, install_root=install))
    return project, state, failure.model_dump(mode="json") if failure else {}


def test_small_flow_and_build_run_get_same_results_from_block(install, tmp_path, monkeypatch):
    # covers: DK-1300a-1
    # angle: seam
    """Two refusals, the question, a check again, the question again and a redraft."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    drafts, answers = [GREEN, reds("two", GREEN), RED], ("retry", "redraft")
    with monkeypatch.context() as patch:
        built, state, failure = _built(install, tmp_path / "build", patch, drafts, *answers)
        expected = _left_behind(built, state)
    with monkeypatch.context() as patch:
        made = small.flow(sup.make_project(install, tmp_path / "small"), patch, drafts).start()
        own = made.project.record().failure
        for action in answers:
            made.answer(action)
        found = _left_behind(made.project, made.values)

    assert [name for name, *_ in expected["records"]] == [
        *["write_failing_tests", "red_gate"] * 2, "open_gate_red_gate", "gate_red_gate",
        "red_gate", "open_gate_red_gate", "gate_red_gate", "write_failing_tests", "red_gate"]
    assert found == expected
    assert _same(made.project, own.model_dump(mode="json")) == _same(built, failure)


def test_a_return_of_the_green_check_gets_the_same_from_the_block(install, tmp_path, monkeypatch):
    # covers: DK-1300a-1
    # angle: seam
    """Two returns with two answers; the coder's draft is kept by the flow around the block."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    drafts = [BROKEN, BROKEN2, RED]
    with monkeypatch.context() as patch:
        built, state, _ = _built(install, tmp_path / "build", patch, drafts)
        expected = _left_behind(built, state)
        refused = [step.output for step in built.steps()
                   if step.node_id == "green_gate" and step.outcome == "failed"]
    with monkeypatch.context() as patch:
        project = sup.make_project(install, tmp_path / "small")
        told = [json.loads(_with(json.dumps(answer), built.workspace, str(project.workspace)))
                for answer in refused]
        given = [told[0], told[-1]]
        made = small.flow(project, patch, drafts, [
            {"code_gate_answer": answer, "write": {_answers.SOURCE_PATH: small.CODE},
             "kept_files": [_answers.SOURCE_PATH]} for answer in given]).start()
        found = _left_behind(project, made.values)

    assert expected["handed on"]["test_attempt"] == 3
    assert found == expected


def test_open_review_findings_get_the_same_from_the_block(install, tmp_path, monkeypatch):
    # covers: DK-1300a-1
    # angle: seam
    """The review gives the tests back, the new ones are not red, a person has them redrafted."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    drafts = [rv.tests("tests 1"), GREEN, rv.tests("tests 3")]
    seen = rv.run(install, tmp_path / "build", [rv.high(rv.ON_TESTS), rv.CLEAN], tests=drafts)
    assert seen.outcome.gate.gate_id == small.QUESTION
    rv.answer(seen, "redraft")
    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    state = dict(sup.graph().read_build_state(sup.RUN_ID, install_root=install))
    expected = _left_behind(seen.project, state)

    given = for_the_test_block({"review_findings": {"code": [], "tests": [rv.ON_TESTS]},
                                "gate_stage": "review", "tests_back": True,
                                "code_gate_answer": {"high_findings": [rv.ON_TESTS]}})
    with monkeypatch.context() as patch:
        made = small.flow(sup.make_project(install, tmp_path / "small"), patch, drafts,
                          [{**given, "write": {_answers.SOURCE_PATH: small.CODE},
                            "kept_files": [_answers.SOURCE_PATH]}]).start()
        assert made.waiting == ("red_decision",), "the run has used its redraft without asking"
        made.answer("redraft")
        found = _left_behind(made.project, made.values)

    assert rv.ON_TESTS in expected["assignments"][1]["goal"]
    assert found == expected


def test_the_build_run_hands_its_steps_the_written_input_only():
    # covers: DK-1300a-1
    # angle: discrimination
    """What the block is not handed cannot reach the test writer; what it is handed is named."""
    state: Any = {
        "ac_id": "A-1", "workspace": "/w", "requirement": {}, "declared": [], "branch": "b",
        "test_files": ["t.py"], "test_attempt": 1, "red_runs": 1, "kept_files": ["x.py"],
        "gate_stage": "green_gate", "code_gate_answer": {"green": False}, "tests_back": True}
    wanted = {name: state[name] for name in state if name not in ("branch", "gate_stage")}

    assert for_the_test_block(state) == wanted
    assert set(wanted) <= set(BlockInput.__annotations__)
    assert "code_gate_answer" not in for_the_test_block({**state, "tests_back": False})
    assert "code_gate_answer" not in for_the_test_block({**state, "gate_stage": "review"})
