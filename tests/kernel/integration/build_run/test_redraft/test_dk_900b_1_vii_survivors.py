"""DK-900b-1-vii: a surviving wrong version gives the tests back to the test writer."""

# criterion: DK-900b-1-vii
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.test_dk_900b_1_review import _surviving_versions
from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_v_three_returns import (
    BROKEN,
    CODE,
    GOOD,
    _drafts,
    _roles,
)

pytestmark = pytest.mark.shared_layout_reader

WRONG_GATE = "gate_wrong_version_check"
CHOICES = ("cancel", "redraft", "retry")
STRONG = GOOD.replace('assert badge(3) == "in-stock"',
                      'assert (badge(3), badge(0)) == ("in-stock", "out-of-stock")')


@dataclass
class _Seen:
    """A run as it stood right after its first drive; a later answer does not change this."""

    project: sup.Project
    outcome: Any
    calls: list[dict[str, Any]]
    nodes: list[str]
    steps: list[Any]

    def roles(self) -> list[str]:
        return [call["role"] for call in self.calls]

    def goals(self, role: str) -> list[str]:
        return [call["goal"] for call in self.calls if call["role"] == role]


_RUNS: dict[str, _Seen] = {}


def _run(key: str, install, factory, tests: list[str], earlier_rule: bool = False) -> _Seen:
    """Build one run once per module; each run takes minutes."""
    if key not in _RUNS:
        with pytest.MonkeyPatch.context() as patch:
            patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
            project = sup.make_project(install, factory.mktemp(key))
            sup.scenario(project, patch)
            _drafts(patch, tests)
            _surviving_versions(patch, 99)
            if earlier_rule:
                _with_the_earlier_rule(patch)
            outcome = sup.start(project)
        _RUNS[key] = _Seen(
            project, outcome, list(project.calls), project.nodes(), project.steps())
    return _RUNS[key]


def _with_the_earlier_rule(patch: pytest.MonkeyPatch) -> None:
    """The rule before this change: a survivor buys one new draft of the coder."""
    from kernel.graphs.build_run import gate_steps

    real = gate_steps.gate_result

    def gate_result(state, stage, passed, answer):
        update = real(state, stage, passed, answer)
        if stage == "wrong_version_check" and not passed:
            redrafted = state.get("redrafted", [])
            redraft = stage not in redrafted
            update.update({"gate_redraft": redraft,
                           "redrafted": [*redrafted, stage] if redraft else redrafted})
            update.pop("kept_files", None)
        return update

    patch.setattr(gate_steps, "gate_result", gate_result)


def _answer(project: sup.Project, action: str, tests: list[str]) -> tuple[Any, list[str]]:
    """Answer the wrong-version question; return the outcome and the roles called for it."""
    paid = len(project.calls)
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
        sup._put(project.install / "config" / "knowledge_sink.json",
                 json.dumps({"operational_log_root": str(project.log_root)}))
        sup.scenario(project, patch)
        _drafts(patch, tests)
        outcome = sup.graph().resume_build_run(
            sup.RUN_ID, {"gate_id": WRONG_GATE, "action": action}, install_root=project.install)
    return outcome, _roles(project)[paid:]


def _fixed(install, factory) -> _Seen:
    """The second test draft catches the wrong version the first one missed."""
    return _run("fixed", install, factory, [GOOD, STRONG])


def _never(install, factory) -> _Seen:
    """One return from the green check, then the tests never catch the wrong version."""
    return _run("never", install, factory, [BROKEN, GOOD])


def test_a_surviving_wrong_version_gives_the_tests_back_to_the_test_writer(
        install, tmp_path_factory):
    # covers: DK-900b-1-vii
    # angle: reachability
    assert STRONG != GOOD
    run = _fixed(install, tmp_path_factory)

    assert run.outcome.status == "waiting_host", run.project.record().failure
    assert run.roles() == ["test-writer", "python-coder", "pr-reviewer", "test-breaker",
                           "test-writer", "pr-reviewer"]


def test_the_test_writer_is_told_the_surviving_wrong_version_and_its_test(
        install, tmp_path_factory):
    # covers: DK-900b-1-vii
    # angle: criterion
    told = _fixed(install, tmp_path_factory).goals("test-writer")[1]

    assert "survivors" in told
    assert _answers.STOCKED in told
    assert f"::{_answers.TEST_NAMES[1]}" in told


def test_the_new_tests_pass_every_check_again_without_a_coder_call(install, tmp_path_factory):
    # covers: DK-900b-1-vii
    # angle: seam
    run = _fixed(install, tmp_path_factory)

    assert run.roles().count("test-breaker") == 1
    assert run.roles().count("pr-reviewer") == 2
    for node in ("red_gate", "green_gate", "wrong_version_check"):
        assert run.nodes.count(node) == 2, node
    assert [step.outcome for step in run.steps if step.node_id == "wrong_version_check"] == [
        "failed", "completed"]
    workspace = run.project.workspace
    assert (workspace / _answers.TEST_PATH).read_text(encoding="utf-8") == STRONG
    assert (workspace / _answers.SOURCE_PATH).read_text(encoding="utf-8") == CODE


def test_the_coder_is_not_asked_when_a_wrong_version_survives(install, tmp_path_factory):
    # covers: DK-900b-1-vii
    # angle: discrimination
    goals = _fixed(install, tmp_path_factory).goals("python-coder")

    assert len(goals) == 1
    assert "survivors" not in goals[0]


def test_a_survivor_the_tests_never_catch_asks_after_three_returns_of_any_kind(
        install, tmp_path_factory):
    # covers: DK-900b-1-vii
    # angle: discrimination
    roles = _never(install, tmp_path_factory).roles()

    assert roles.count("test-writer") == 4
    assert roles.count("python-coder") == 1
    assert roles.count("test-breaker") == 2  # DK-900b-1-xvi: prepared again once


def test_a_return_for_a_survivor_keeps_the_coders_own_redraft(install, tmp_path_factory):
    # covers: DK-900b-1-vii
    # angle: discrimination
    """The returned tests fail the green check: the coder drafts once before they go back."""
    run = _run("keeps", install, tmp_path_factory, [GOOD, BROKEN, STRONG])

    assert run.outcome.status == "waiting_host", run.project.record().failure
    assert run.roles() == ["test-writer", "python-coder", "pr-reviewer", "test-breaker",
                           "test-writer", "python-coder", "test-writer", "pr-reviewer"]


def test_a_person_is_asked_when_a_wrong_version_survives_after_the_third_return(
        install, tmp_path_factory):
    # covers: DK-900b-1-vii
    # angle: boundary
    run = _never(install, tmp_path_factory)

    assert run.outcome.status == "waiting_human", run.project.record().failure
    assert run.outcome.gate.gate_id == WRONG_GATE
    assert tuple(sorted(run.outcome.gate.choices)) == CHOICES


def test_after_the_third_return_a_persons_redraft_has_the_coder_draft(
        install, tmp_path_factory):
    # covers: DK-900b-1-vii
    # angle: boundary
    project = _never(install, tmp_path_factory).project

    again, called = _answer(project, "retry", [GOOD])

    assert (again.status, again.gate.gate_id) == ("waiting_human", WRONG_GATE)
    assert called == [], "a retry calls no model"

    again, called = _answer(project, "redraft", [GOOD])

    assert (again.status, again.gate.gate_id) == ("waiting_human", WRONG_GATE)
    assert called == ["python-coder", "pr-reviewer"]


def test_a_run_stopped_before_this_change_continues_and_a_redraft_can_give_the_tests_back(
        install, tmp_path_factory):
    # covers: DK-900b-1-vii
    # angle: boundary
    run = _run("old", install, tmp_path_factory, [GOOD], earlier_rule=True)
    assert run.outcome.status == "waiting_human", run.project.record().failure
    assert run.outcome.gate.gate_id == WRONG_GATE
    assert run.roles() == ["test-writer", "python-coder", "pr-reviewer", "test-breaker",
                           "python-coder", "pr-reviewer"]

    again, called = _answer(run.project, "retry", [STRONG])

    assert (again.status, again.gate.gate_id) == ("waiting_human", WRONG_GATE)
    assert called == [], "a check run again on the same files sends nothing back"

    done, called = _answer(run.project, "redraft", [STRONG])

    assert done.status == "waiting_host", run.project.record().failure
    assert called == ["python-coder", "pr-reviewer", "test-writer", "pr-reviewer"]
