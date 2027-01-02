"""DK-1300a-1: the test block runs on its own written input and output, in a second small flow."""

# criterion: DK-1300a-1
from __future__ import annotations

import functools
import importlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

from kernel.graphs.test_block import state as block_state
from kernel.graphs.test_block import steps
from kernel.graphs.workspace_steps.env import StageStop
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.test_block import _small_flow as small
from tests.kernel.integration.build_run.test_block._small_flow import GREEN, RED, reds

pytestmark = pytest.mark.shared_layout_reader

ROOT = Path(__file__).resolve().parents[5]
REASON = "all_new_tests_green_at_baseline"
FINDING = "unit_tests/test_x.py:16 the test only calls a pure function END-OF-FINDING"
CHECK = {"green": False, "failing_tests": ["unit_tests/test_x.py::test_flaky CHECK-ANSWER"]}
BLOCK_FILES = ("__init__", "graph", "state", "steps")
SHARED_FILES = ("__init__", "drafts", "env", "gates", "models", "scripts", "tree")


def test_test_writer_gets_findings_and_earlier_tests_on_return_run(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: criterion
    """First the check gives the tests back, then the review; its findings stay open."""
    made = small.flow(project, monkeypatch, [reds("one"), reds("two"), GREEN, reds("four")], [
        {"code_gate_answer": CHECK, "write": {_answers.SOURCE_PATH: small.CODE},
         "kept_files": [_answers.SOURCE_PATH]},
        {"code_gate_answer": None, "open_review_findings": FINDING, "kept_files": []}])
    made.start()
    made.answer("redraft")

    first, second, third, fourth = made.told()
    assert "## previous_tests" not in first and "## red_gate_answer" not in first
    assert "CHECK-ANSWER" in second and "# one" in second and FINDING not in second
    assert FINDING in third and "# two" in third
    assert "CHECK-ANSWER" not in third and "## red_gate_answer" not in third
    assert FINDING in fourth and REASON in fourth, "a finding stays open over a refused draft"
    assert [list(step.state_keys_read) for step in made.records("write_failing_tests")] == [
        ["requirement"], ["requirement", "code_gate_answer", "previous_tests"],
        ["requirement", "open_review_findings", "previous_tests"],
        ["requirement", "red_gate_answer", "open_review_findings", "previous_tests"]]
    assert made.values["test_files"] == [_answers.TEST_PATH]


def test_a_kept_coder_draft_is_out_of_the_workspace_when_the_new_tests_are_checked(
        project, monkeypatch):
    # covers: DK-1300a-1
    # angle: seam
    """With the draft still there the new tests would be green, and the red check refuse them."""
    made = small.flow(project, monkeypatch, [reds("one"), reds("two")], [
        {"code_gate_answer": CHECK, "write": {_answers.SOURCE_PATH: small.CODE},
         "kept_files": [_answers.SOURCE_PATH]}]).start()

    assert made.outcomes("red_gate") == ["completed", "completed"]
    source = project.workspace / _answers.SOURCE_PATH
    assert source.read_text(encoding="utf-8") == _answers.BEFORE


def test_block_hands_back_accepted_tests_when_red_check_accepts(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: criterion
    made = small.flow(project, monkeypatch, [RED]).start()

    assert (made.values["test_files"], made.values["cancelled"]) == ([_answers.TEST_PATH], False)
    assert made.tests_on_disk() == RED
    assert (made.outcomes("write_failing_tests"), made.outcomes("red_gate")) == (
        ["completed"], ["completed"])


def test_block_does_not_ask_when_red_check_accepts(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: criterion
    made = small.flow(project, monkeypatch, [RED]).start()

    assert made.waiting == ()
    assert [step for step in project.steps() if step.node_kind == "gate"] == []
    assert project.record().failure is None


def test_block_redrafts_once_without_asking_when_red_check_refuses(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: criterion
    made = small.flow(project, monkeypatch, [GREEN, RED]).start()

    assert made.waiting == () and made.values["test_files"] == [_answers.TEST_PATH]
    _, second = made.told()
    assert REASON in second, "the redraft is told why the check refused"
    assert "## previous_tests" in second and _answers.TEST_NAMES[2] in second
    assert [step for step in project.steps() if step.node_kind == "gate"] == []


def test_red_check_runs_again_on_redrafted_tests(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: criterion
    made = small.flow(project, monkeypatch, [GREEN, RED]).start()

    assert project.nodes() == ["write_failing_tests", "red_gate"] * 2
    assert made.outcomes("red_gate") == ["failed", "completed"]
    assert made.records("red_gate")[1].output["gate_passed"] is True


def test_block_asks_retry_redraft_cancel_when_red_check_still_refuses(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: criterion
    made = small.flow(project, monkeypatch, [GREEN]).start()

    assert made.waiting == ("red_decision",)
    record = project.record()
    assert (record.status.value, record.failure.code) == ("waiting_human", REASON)
    (name,) = made.questions()
    question = project.store().load_interaction(sup.RUN_ID, name.removesuffix(".json"))
    assert [choice.id for choice in question.choices] == ["retry", "redraft", "cancel"]
    assert REASON in question.question and _answers.TEST_PATH in question.question


def test_block_makes_no_second_redraft_before_the_question(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: boundary
    made = small.flow(project, monkeypatch, [GREEN]).start()

    assert made.waiting == ("red_decision",)
    assert project.nodes() == ["write_failing_tests", "red_gate"] * 2 + [f"open_{small.QUESTION}"]
    assert len(made.told()) == 2


def test_block_hands_back_cancelled_on_cancel(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: criterion
    made = small.flow(project, monkeypatch, [GREEN], [{"code_gate_answer": CHECK}]).start()
    made.answer("cancel")

    assert made.waiting == ()
    assert (made.values["cancelled"], made.values["test_files"]) == (True, [])
    assert "given_back" not in made.values, "the flow around it acts on the cancel"
    assert len(made.told()) == 2


def test_retry_reruns_red_check_and_redraft_calls_test_writer(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: criterion
    made = small.flow(project, monkeypatch, [GREEN, GREEN, RED]).start()

    made.answer("retry")
    assert (len(made.told()), len(made.records("red_gate"))) == (2, 3)
    assert made.waiting == ("red_decision",) and len(made.questions()) == 2

    made.answer("redraft")
    assert (len(made.told()), len(made.records("red_gate"))) == (3, 4)
    assert made.waiting == () and made.values["cancelled"] is False


@pytest.mark.parametrize("unknown", ["maybe", "", "Cancel"])
def test_an_answer_the_question_does_not_offer_decides_nothing(project, monkeypatch, unknown):
    # covers: DK-1300a-1
    # angle: failure
    made = small.flow(project, monkeypatch, [GREEN, GREEN, RED]).start()
    before = (project.nodes(), made.questions())

    made.answer(unknown)
    assert made.waiting == ("red_decision",), "it still waits at the same question"
    assert (project.nodes(), made.questions()) == before

    made.answer("redraft")
    assert made.waiting == () and made.values["cancelled"] is False


def test_an_answer_to_an_earlier_question_decides_nothing(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: failure
    made = small.flow(project, monkeypatch, [GREEN, GREEN, RED]).start()
    first = made.question
    made.answer("retry")
    before = (project.nodes(), made.questions())

    made.answer("cancel", asked=first)

    assert made.waiting == ("red_decision",) and made.question != first
    assert (project.nodes(), made.questions()) == before


def test_block_reads_only_its_written_input(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: criterion
    """The flow around it has values of its own, some under the very names the steps use."""
    handed: list[tuple[str, dict[str, Any]]] = []
    for name in ("write_failing_tests", "red_gate", "open_red_gate"):
        def step(env, state, real=getattr(steps, name)):
            handed.append((real.__name__, json.loads(small.plain(state))))
            return real(env, state)

        monkeypatch.setattr(steps, name, functools.wraps(getattr(steps, name))(step))
    made = small.flow(project, monkeypatch, [GREEN, GREEN, RED]).start(**small.OWN)
    made.answer("redraft")

    assert [name for name, _ in handed] == [
        *["write_failing_tests", "red_gate"] * 2, "open_red_gate", "write_failing_tests",
        "red_gate"]
    assert set(handed[0][1]) <= set(block_state.BlockInput.__annotations__), handed[0][1]
    assert "POISON" not in small.plain(handed)
    assert "POISON" not in small.plain(made.told())
    for name in set(small.OWN) - set(block_state.BlockOutput.__annotations__):
        assert made.values[name] == small.OWN[name], f"the block wrote the flow's own {name}"


def test_block_imports_nothing_of_the_build_run():
    # covers: DK-1300a-1
    # angle: discrimination
    done = subprocess.run(
        [sys.executable, "-c", "import sys, kernel.graphs.test_block.graph\n"
         "print([name for name in sys.modules if name.startswith('kernel.graphs.build_run')])"],
        cwd=ROOT, capture_output=True, encoding="utf-8", timeout=120, check=False)
    assert (done.returncode, done.stdout.strip()) == (0, "[]"), done.stdout + done.stderr
    for folder in ("test_block", "workspace_steps"):
        for path in (ROOT / "kernel" / "graphs" / folder).glob("*.py"):
            imports = [line for line in path.read_text(encoding="utf-8").splitlines()
                       if "import" in line and "kernel.graphs.build_run" in line]
            assert imports == [], path


def test_answer_reaches_waiting_question_step_inside_block(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: criterion
    made = small.flow(project, monkeypatch, [GREEN, GREEN, RED]).start()
    assert made.waiting == ("red_decision",) and made.records(small.QUESTION) == []

    made.answer("redraft")

    assert made.outcomes(small.QUESTION) == ["completed"]
    assert made.values["test_files"] == [_answers.TEST_PATH] and made.tests_on_disk() == RED


def test_continue_does_not_call_test_writer_or_red_check_again(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: criterion
    """Every drive builds the graph again and reads the checkpoint from the disk."""
    made = small.flow(project, monkeypatch, [GREEN, GREEN, RED]).start()
    paid = [(step.id, step.node_id) for step in project.steps()]

    made.answer("cancel")

    assert len(made.told()) == 2
    assert [(step.id, step.node_id) for step in project.steps()][:len(paid)] == paid
    assert project.nodes()[len(paid):] == [small.QUESTION]


def test_a_block_that_stopped_at_its_check_does_not_pay_the_draft_again(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: failure
    """A person's file stops the red check; the run is continued when it is gone."""
    made = small.flow(project, monkeypatch, [RED])
    mine = project.workspace / "mine.txt"
    real = steps.drafts.apply

    def applied(*args: Any) -> Any:
        names = real(*args)
        sup._put(mine, "mine\n")
        return names

    with monkeypatch.context() as patch:
        patch.setattr(steps.drafts, "apply", applied)
        with pytest.raises(StageStop) as stopped:
            made.start()
    assert (stopped.value.node, stopped.value.code) == ("red_gate", "foreign_changes")
    assert made.waiting == ("red_gate",)

    mine.unlink()
    made.go_on()

    assert made.values["test_files"] == [_answers.TEST_PATH]
    assert (len(made.told()), made.outcomes("red_gate")) == (1, ["completed"])


def test_an_answer_is_used_up_when_the_block_dies_while_it_asks_again(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: failure
    """The process ends between the second question and its wait; the old answer is not its answer."""
    made = small.flow(project, monkeypatch, [GREEN, GREEN, RED]).start()
    real = steps.runtime.record_step

    def dies(*args: Any, **more: Any) -> Any:
        if args[2] == f"open_{small.QUESTION}":
            raise KeyboardInterrupt
        return real(*args, **more)

    with monkeypatch.context() as patch:
        patch.setattr(steps.runtime, "record_step", dies)
        with pytest.raises(KeyboardInterrupt):
            made.answer("retry")
    checks = len(made.records("red_gate"))

    made.go_on()

    assert made.waiting == ("red_decision",)
    assert (len(made.questions()), len(made.records("red_gate")), len(made.told())) == (
        2, checks, 2)
    made.answer("redraft")
    assert made.waiting == () and len(made.told()) == 3


def test_model_call_count_equals_with_and_without_pause(install, tmp_path, monkeypatch):
    # covers: DK-1300a-1
    # angle: criterion
    """The same drafts and the same answer, once given at once and once after a stop."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    with monkeypatch.context() as patch:
        straight = small.flow(
            sup.make_project(install, tmp_path / "straight"), patch, [GREEN, GREEN, RED])
        patch.setattr(steps, "interrupt", lambda asked: {"action": "redraft", **asked})
        straight.start()
    usage = [step.usage for step in straight.project.steps()]
    nodes = straight.project.nodes()
    assert straight.waiting == () and straight.values["cancelled"] is False

    with monkeypatch.context() as patch:
        paused = small.flow(
            sup.make_project(install, tmp_path / "paused"), patch, [GREEN, GREEN, RED]).start()
        assert paused.waiting == ("red_decision",)
        paused.answer("redraft")

        assert len(paused.told()) == len(straight.told()) == 3
        assert paused.project.nodes() == nodes
        assert [step.usage for step in paused.project.steps()] == usage


def test_test_block_is_reachable_through_its_public_entry_from_the_small_flow(
        project, monkeypatch):
    # covers: DK-1300a-1
    # angle: reachability
    made = small.flow(project, monkeypatch, [RED]).start()

    writer, check = project.steps()
    assert (writer.node_id, writer.node_kind, writer.model_called) == (
        "write_failing_tests", "model", True)
    assert (check.node_id, check.node_kind, check.model_called) == ("red_gate", "code", False)
    assert made.values["test_files"] == [_answers.TEST_PATH]


def test_block_files_are_listed_in_install_and_package_boundary():
    # covers: DK-1300a-1
    # angle: criterion
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        listed = importlib.import_module("build_phases_graph_runs").GRAPH_RUN_FILES
    finally:
        sys.path.pop(0)
    boundary = json.loads((ROOT / "config" / "package_boundary.json").read_text("utf-8"))
    items = {name for key, section in boundary["sections"].items() if "graph-run" in key
             for name in section.get("items", {})}
    for folder, names in (("test_block", BLOCK_FILES), ("workspace_steps", SHARED_FILES)):
        found = {path.stem for path in (ROOT / "kernel" / "graphs" / folder).glob("*.py")}
        assert found == set(names), folder
        for name in names:
            assert f"kernel/graphs/{folder}/{name}.py" in listed
            assert f"graphs/{folder}/{name}.py" in items
