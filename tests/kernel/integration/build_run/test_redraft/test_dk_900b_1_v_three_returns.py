"""DK-900b-1-v: a build run gives faulty tests back to the test writer up to three times."""

# criterion: DK-900b-1-v
from __future__ import annotations

from collections.abc import Callable
import json
from typing import Any

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

GREEN_GATE = "gate_green_gate"
GOOD = _answers.test_file("red")
BROKEN = GOOD.replace('"scripts/x.py"', '"missing/x.py"')
BROKEN2 = GOOD.replace('"scripts/x.py"', '"missing2/x.py"')
TAG = f"# {_answers.AC_ID}\n"
CODE = TAG + _answers.AFTER
_RUNS: dict[str, tuple[Any, Any]] = {}


def _drafts(patch: pytest.MonkeyPatch, tests: list[str],
            codes: list[dict[str, str]] | None = None) -> None:
    """The n-th drafts of the test writer and the coder; the last one stays."""
    from kernel.standalone_agent.families import build_authors

    real = build_authors.scripted
    made = {"new-tests": 0, "targets": 0}

    def author(profile, case):
        payload, files, usage = real(profile, case)
        made[profile.writes] += 1
        number = made[profile.writes]
        if profile.writes == "new-tests":
            proposed = {_answers.TEST_PATH: tests[min(number, len(tests)) - 1]}
        else:
            proposed = (codes or [{_answers.SOURCE_PATH: CODE}])[
                min(number, len(codes or [1])) - 1]
        payload = {**payload, profile.files_key: list(proposed)}
        return payload, [type(files[0])(name, text) for name, text in proposed.items()], usage

    patch.setattr(build_authors, "scripted", author)


def _with_state(patch: pytest.MonkeyPatch, change: Callable[[dict], dict]) -> None:
    """Let the green gate see a state changed by ``change``, as a checkpoint of another time."""
    from kernel.graphs.build_run import gate_steps, graph

    def green_gate(env, state):
        return gate_steps.green_gate(env, change(dict(state)))

    patch.setattr(graph, "_LINE", tuple(
        green_gate if step is gate_steps.green_gate else step for step in graph._LINE))


def _run(key, install, factory, tests, codes=None, change=None):
    """Build one run once per module; each run takes minutes."""
    if key not in _RUNS:
        with pytest.MonkeyPatch.context() as patch:
            patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
            project = sup.make_project(install, factory.mktemp(key))
            sup.scenario(project, patch)
            _drafts(patch, tests, codes)
            if change is not None:
                _with_state(patch, change)
            outcome = sup.start(project)
        _RUNS[key] = (project, outcome)
    return _RUNS[key]


def _roles(project) -> list[str]:
    return [call["role"] for call in project.calls]


def _retry(project):
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
        sup._put(project.install / "config" / "knowledge_sink.json",
                 json.dumps({"operational_log_root": str(project.log_root)}))
        sup.scenario(project, patch)
        return sup.graph().resume_build_run(
            sup.RUN_ID, {"gate_id": GREEN_GATE, "action": "retry"},
            install_root=project.install)


def _second(install, factory):
    return _run("second", install, factory, [BROKEN, BROKEN2, GOOD])


def _every(install, factory):
    return _run("every", install, factory, [BROKEN])


def _differently(install, factory):
    """One return, then a coder redraft that fails another way than the kept draft. Its length
    differs too: Python reuses a compiled file of the same size and second."""
    codes = [{_answers.SOURCE_PATH: CODE.replace('"out-of-stock"', word)}
             for word in ('"gone"', '"sold-off"')]
    return _run("differently", install, factory, [BROKEN, GOOD], codes)


def test_the_tests_go_back_a_second_time_and_the_run_ends(install, tmp_path_factory):
    # covers: DK-900b-1-v
    # angle: reachability
    assert BROKEN != BROKEN2
    project, outcome = _second(install, tmp_path_factory)

    assert outcome.status == "waiting_host", project.record().failure
    assert _roles(project) == ["test-writer", "python-coder", "test-writer", "python-coder",
                               "test-writer", "pr-reviewer", "test-breaker"]


def test_after_a_return_a_coder_with_its_redraft_left_drafts_first(install, tmp_path_factory):
    # covers: DK-900b-1-v
    # angle: discrimination
    project, _ = _second(install, tmp_path_factory)

    assert _roles(project)[:4] == ["test-writer", "python-coder", "test-writer", "python-coder"]
    assert "missing2" in project.calls[3]["goal"]


def test_new_code_that_fails_differently_after_a_return_asks_a_person(
        install, tmp_path_factory):
    # covers: DK-900b-1-v
    # angle: discrimination
    project, outcome = _differently(install, tmp_path_factory)

    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.gate_id == GREEN_GATE
    assert _roles(project) == ["test-writer", "python-coder", "test-writer", "python-coder"]
    assert "gone" in project.calls[3]["goal"]


def test_three_returns_then_a_person_is_asked(install, tmp_path_factory):
    # covers: DK-900b-1-v
    # angle: discrimination
    project, outcome = _every(install, tmp_path_factory)

    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.gate_id == GREEN_GATE
    roles = _roles(project)
    assert roles.count("test-writer") == 4
    assert roles.count("python-coder") == 2


def test_without_a_coder_redraft_the_new_tests_go_back(install, tmp_path_factory):
    # covers: DK-900b-1-v
    # angle: discrimination
    project, _ = _every(install, tmp_path_factory)

    writers = [i for i, role in enumerate(_roles(project)) if role == "test-writer"]
    assert len(writers) == 4
    assert writers[3] == writers[2] + 1
    assert "FileNotFoundError" in project.calls[writers[3]]["goal"]


def test_a_return_keeps_the_coders_redraft(install, tmp_path_factory):
    # covers: DK-900b-1-v
    # angle: criterion
    project, _ = _every(install, tmp_path_factory)

    assert _roles(project)[:4] == ["test-writer", "python-coder", "test-writer", "python-coder"]
    assert "FileNotFoundError" in project.calls[3]["goal"]


def test_a_retry_after_three_returns_calls_no_model(install, tmp_path_factory):
    # covers: DK-900b-1-v
    # angle: boundary
    project, outcome = _every(install, tmp_path_factory)
    assert outcome.status == "waiting_human", project.record().failure
    before = len(project.calls)

    again = _retry(project)

    assert (again.status, again.gate.gate_id) == ("waiting_human", GREEN_GATE)
    assert len(project.calls) == before

    # A check run again on the same files, with one return made, sends nothing back.
    other, waiting = _differently(install, tmp_path_factory)
    assert waiting.status == "waiting_human", other.record().failure
    assert _roles(other).count("test-writer") == 2, "one return is made, two are left"
    paid = len(other.calls)

    again = _retry(other)

    assert (again.status, again.gate.gate_id) == ("waiting_human", GREEN_GATE)
    assert len(other.calls) == paid


def test_a_return_made_before_this_change_counts(install, tmp_path_factory):
    # covers: DK-900b-1-v
    # angle: boundary
    def earlier_code(state: dict) -> dict:
        if not state.get("green_runs"):  # the checkpoint of a run that returned once
            state["tests_redrafted"] = True
            state.pop("test_returns", None)
            state.pop("tests_unchecked", None)
        return state

    project, outcome = _run("before", install, tmp_path_factory, [BROKEN], change=earlier_code)

    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.gate_id == GREEN_GATE
    assert _roles(project).count("test-writer") == 3
