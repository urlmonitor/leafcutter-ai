"""DK-900b-1-iii: a test redraft in a run that stops, was begun before the rule or is cancelled."""

from __future__ import annotations

from collections.abc import Callable
import json

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.test_dk_900b_1_review import (
    CHOICES,
    GREEN_GATE,
    _answer,
    _continue,
    _roles,
)

pytestmark = pytest.mark.shared_layout_reader

GOOD = _answers.test_file("red")
BROKEN = GOOD.replace('"scripts/x.py"', '"missing/x.py"')
#: The stocked test fails in the same way always; the sold-out one is repaired by the code.
HALF_BROKEN = GOOD.replace('assert badge(3) == "in-stock"',
                           'open(Path(__file__).parent / "missing" / "x.txt")')
TAG = f"# {_answers.AC_ID}\n"
CODE = TAG + _answers.AFTER
NEW, DROPPED = "scripts/y.py", "scripts/z.py"
MINE = "scripts/mine.py"


def _drafts(patch: pytest.MonkeyPatch, tests: list[str], codes: list[dict[str, str]] | None = None,
            on_tests: Callable[[int], None] = lambda number: None) -> None:
    """The n-th drafts of the test writer and the coder; the last one stays."""
    from kernel.standalone_agent.families import build_authors

    real = build_authors.scripted
    made = {"new-tests": 0, "targets": 0}

    def author(profile, case):
        payload, files, usage = real(profile, case)
        made[profile.writes] += 1
        number = made[profile.writes]
        if profile.writes == "new-tests":
            on_tests(number)
            proposed = {_answers.TEST_PATH: tests[min(number, len(tests)) - 1]}
        else:
            proposed = (codes or [{_answers.SOURCE_PATH: CODE}])[
                min(number, len(codes or [1])) - 1]
        payload = {**payload, profile.files_key: list(proposed)}
        return payload, [type(files[0])(name, text) for name, text in proposed.items()], usage

    patch.setattr(build_authors, "scripted", author)


def _source(project: sup.Project) -> str:
    return (project.workspace / _answers.SOURCE_PATH).read_text(encoding="utf-8")


def _outcomes(project: sup.Project, node: str) -> list[str]:
    return [step.outcome for step in project.steps() if step.node_id == node]


def test_a_run_that_stops_twice_on_the_way_puts_the_kept_draft_back(project, monkeypatch):
    # covers: DK-900b-1-iii
    # angle: failure
    """It stops in the second test draft and again before the kept draft is put back."""
    from kernel.graphs.build_run import gate_steps
    from kernel.standalone_agent.errors import ProviderUnavailableError

    def unavailable(number: int) -> None:
        if number == 2:
            message = "the provider is away"
            raise ProviderUnavailableError(message)

    sup.scenario(project, monkeypatch)
    _drafts(monkeypatch, [BROKEN, BROKEN, GOOD], on_tests=unavailable)

    assert sup.start(project).status == "failed"
    failure = project.record().failure
    assert (failure.node, failure.code) == ("write_failing_tests", "provider_unavailable")
    assert _source(project) == _answers.BEFORE
    assert not (project.workspace / _answers.TEST_PATH).exists()

    real = gate_steps._gate

    def person_adds_a_file(env, state, node, command):
        answer = real(env, state, node, command)
        if node == "red_gate":
            sup._put(project.workspace / MINE, "# mine\n")
        return answer

    with monkeypatch.context() as during:
        during.setattr(gate_steps, "_gate", person_adds_a_file)
        assert _continue(project).status == "failed"
    failure = project.record().failure
    assert (failure.node, failure.code) == ("implement", "foreign_changes")
    assert _source(project) == _answers.BEFORE

    (project.workspace / MINE).unlink()
    assert _continue(project).status == "waiting_host", project.record().failure

    assert _roles(project).count("python-coder") == 1
    assert "FileNotFoundError" in project.calls[3]["goal"], "the green check's answer is kept"
    assert _source(project) == CODE
    assert _outcomes(project, "green_gate") == ["failed", "completed"]


def test_a_run_begun_before_the_rule_goes_on_as_before_until_new_code_comes(
        project, monkeypatch):
    # covers: DK-900b-1-iii
    # angle: regression
    from kernel.graphs.build_run import gate_steps, graph

    def green_gate(env, state):  # as the earlier code left the state
        update = gate_steps.green_gate(env, {**state, "test_returns": 3})
        return {name: value for name, value in update.items()
                if name not in ("checked_attempt", "tests_back", "tests_redrafted", "kept_files",
                                "test_returns", "tests_unchecked")}

    sup.scenario(project, monkeypatch)
    _drafts(monkeypatch, [BROKEN, GOOD])
    with monkeypatch.context() as before:
        before.setattr(graph, "_LINE", tuple(
            green_gate if step is gate_steps.green_gate else step for step in graph._LINE))
        waiting = sup.start(project)
    assert waiting.status == "waiting_human", project.record().failure
    assert (waiting.gate.gate_id, tuple(sorted(waiting.gate.choices))) == (GREEN_GATE, CHOICES)
    paid = ["test-writer", "python-coder", "python-coder"]
    assert _roles(project) == paid

    again = _answer(project, GREEN_GATE, "retry")

    assert (again.status, again.gate.gate_id) == ("waiting_human", GREEN_GATE)
    assert _roles(project) == paid
    packet = project.store().load_interaction(sup.RUN_ID, again.gate.interaction_id)
    assert packet.question.startswith(f"The green_gate failed again for {_answers.AC_ID}: ")
    assert packet.question.endswith(" Retry the gate, redraft the code or cancel?")

    assert _answer(project, GREEN_GATE, "redraft").status == "waiting_host"

    assert _roles(project) == [*paid, "python-coder", "test-writer", "pr-reviewer",
                               "test-breaker"]


@pytest.fixture
def three_files(install, tmp_path, monkeypatch) -> sup.Project:
    """A requirement whose code may be three files, two of them new."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    declared = [*_answers.RECORD["declared_files"],
                *({"path": path, "state": "to_be_created"} for path in (NEW, DROPPED))]
    return sup.make_project(install, tmp_path, changes={"declared_files": declared})


_CODES = [{_answers.SOURCE_PATH: CODE, DROPPED: TAG + "Z = 1\n"},
          {_answers.SOURCE_PATH: CODE, NEW: TAG + "Y = 1\n"}]


def test_only_the_files_of_the_latest_draft_are_put_back(three_files, monkeypatch):
    # covers: DK-900b-1-iii
    # angle: boundary
    project, seen = three_files, []

    def look(number: int) -> None:
        if number == 2:
            seen.extend([_source(project), *(
                (project.workspace / path).exists() for path in (NEW, DROPPED))])

    sup.scenario(project, monkeypatch)
    _drafts(monkeypatch, [HALF_BROKEN, GOOD], _CODES, look)

    assert sup.start(project).status == "waiting_host", project.record().failure

    assert _roles(project)[:4] == ["test-writer", "python-coder", "python-coder", "test-writer"]
    assert seen == [_answers.BEFORE, False, False]
    assert _source(project) == CODE
    assert (project.workspace / NEW).read_text(encoding="utf-8") == TAG + "Y = 1\n"
    assert not (project.workspace / DROPPED).exists()
    (commit,) = project.step_calls("commit_changes")
    assert NEW in commit["paths"] and DROPPED not in commit["paths"]


def test_cancelling_after_refused_new_tests_leaves_nothing_behind(three_files, monkeypatch):
    # covers: DK-900b-1-iii
    # angle: failure
    project = three_files
    record = (project.workspace / _answers.RECORD_PATH).read_bytes()
    sup.scenario(project, monkeypatch)
    _drafts(monkeypatch, [HALF_BROKEN, _answers.test_file("green")], _CODES)
    waiting = sup.start(project)
    assert waiting.status == "waiting_human", project.record().failure
    assert (waiting.gate.gate_id, tuple(sorted(waiting.gate.choices))) == (
        "gate_red_gate", CHOICES)
    ledger = project.log_root / "runs" / sup.RUN_ID / "ledger.json"
    assert sorted(json.loads(ledger.read_text(encoding="utf-8"))["owned"]) == [
        _answers.RECORD_PATH, _answers.TEST_PATH]

    assert _answer(project, "gate_red_gate", "cancel").status == "cancelled"

    assert (project.workspace / _answers.RECORD_PATH).read_bytes() == record
    assert sup.git(project.workspace, "status", "--porcelain", "-uall") == ""
    assert json.loads(ledger.read_text(encoding="utf-8"))["owned"] == {}
