"""DK-900b-1-iii: tests that fail as before go back once to the test writer."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

GREEN_GATE, RED_GATE = "gate_green_gate", "gate_red_gate"
GOOD = _answers.test_file("red")
BROKEN = GOOD.replace('"scripts/x.py"', '"missing/x.py"')
_RUNS: dict[str, tuple[Any, Any, dict]] = {}


def _wrap(patch, tests=(), codes=(), seen=None):
    """Replace the n-th draft of the test writer / the coder; None keeps the real one."""
    from kernel.standalone_agent.families import build_authors

    real = build_authors.scripted
    count = {"tests": 0, "codes": 0}

    def author(profile, case):
        payload, files, usage = real(profile, case)
        is_tests = profile.writes == "new-tests"
        kind, drafts = ("tests", tests) if is_tests else ("codes", codes)
        index = count[kind]
        count[kind] += 1
        if is_tests and seen is not None and index == 1:
            workspace = seen["workspace"]
            seen["source"] = (workspace / _answers.SOURCE_PATH).read_text(encoding="utf-8")
            seen["test_exists"] = (workspace / _answers.TEST_PATH).exists()
        if index < len(drafts) and drafts[index] is not None:
            files = [type(files[0])(files[0].filename, drafts[index])]
        return payload, files, usage

    patch.setattr(build_authors, "scripted", author)


def _built(key, install, factory, tests=(), codes=()):
    """Build one run once per module; each run takes minutes."""
    if key not in _RUNS:
        with pytest.MonkeyPatch.context() as patch:
            patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
            project = sup.make_project(install, factory.mktemp(key))
            sup.scenario(project, patch)
            seen: dict = {"workspace": project.workspace}
            _wrap(patch, tests, codes, seen)
            outcome = sup.start(project)
        _RUNS[key] = (project, outcome, seen)
    return _RUNS[key]


def _roles(project) -> list[str]:
    return [call["role"] for call in project.calls]


def _outcomes(project, node: str) -> list[str]:
    return [str(getattr(s.outcome, "value", s.outcome))
            for s in project.steps() if s.node_id == node]


def _same_as_before(key, install, factory):
    return _built(key, install, factory, tests=[BROKEN])


def _differently(key, install, factory):
    codes = [f"# {_answers.AC_ID} note\n" + _answers.BEFORE,
             f"# {_answers.AC_ID}\n" + _answers.AFTER.replace('"out-of-stock"', '"gone"')]
    return _built(key, install, factory, codes=codes)


def test_tests_that_fail_as_before_go_back_to_the_test_writer_with_the_errors(
        install, tmp_path_factory):
    # covers: DK-900b-1-iii
    # angle: criterion
    assert BROKEN != GOOD
    project, outcome, _ = _same_as_before("asbefore", install, tmp_path_factory)

    assert outcome.status == "waiting_host", project.record().failure
    assert _roles(project) == ["test-writer", "python-coder", "test-writer", "pr-reviewer",
                               "test-breaker"]
    goal = project.calls[2]["goal"]
    assert "failing_tests" in goal and "FileNotFoundError" in goal


def test_the_new_tests_are_judged_on_the_unchanged_code(install, tmp_path_factory):
    # covers: DK-900b-1-iii
    # angle: seam
    project, _, seen = _same_as_before("asbefore", install, tmp_path_factory)

    assert seen["source"] == _answers.BEFORE
    assert seen["test_exists"] is False
    assert _outcomes(project, "red_gate")[-2:] == ["completed", "completed"]


def test_the_kept_draft_is_put_back_without_a_second_coder_call(install, tmp_path_factory):
    # covers: DK-900b-1-iii
    # angle: real_artifact
    project, _, _ = _same_as_before("asbefore", install, tmp_path_factory)

    assert _roles(project).count("python-coder") == 1
    assert _outcomes(project, "green_gate") == ["failed", "completed"]
    assert (project.workspace / _answers.SOURCE_PATH).read_text(encoding="utf-8") == (
        f"# {_answers.AC_ID}\n" + _answers.AFTER)
    assert (project.workspace / _answers.TEST_PATH).read_text(encoding="utf-8") == GOOD


def test_the_test_redraft_is_reached_from_start_build_run(install, tmp_path_factory):
    # covers: DK-900b-1-iii
    # angle: reachability
    project, _, _ = _same_as_before("asbefore", install, tmp_path_factory)
    steps = project.steps()
    writes = [i for i, s in enumerate(steps)
              if s.node_id == "write_failing_tests" and s.node_kind == "model"]
    failed = [i for i, s in enumerate(steps) if s.node_id == "green_gate"
              and str(getattr(s.outcome, "value", s.outcome)) == "failed"]

    assert len(writes) == 2
    assert failed and failed[0] < writes[1]


def test_it_happens_once_and_leaves_the_coders_own_redraft(install, tmp_path_factory):
    # covers: DK-900b-1-iii
    # angle: discrimination
    """DK-900b-1-v raised the limit to three: a second broken draft no longer asks."""
    project, outcome, _ = _built("once", install, tmp_path_factory, tests=[BROKEN, BROKEN])

    assert outcome.status == "waiting_host", project.record().failure
    assert _roles(project) == ["test-writer", "python-coder", "test-writer", "python-coder",
                               "test-writer", "pr-reviewer", "test-breaker"]
    assert [s for s in project.steps() if s.node_kind == "gate"] == []


def test_comment_only_and_differently_failing_drafts_go_back_to_the_coder(
        install, tmp_path_factory):
    # covers: DK-900b-1-iii
    # angle: discrimination
    project, outcome, _ = _differently("differently", install, tmp_path_factory)

    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.gate_id == GREEN_GATE
    assert _roles(project) == ["test-writer", "python-coder", "python-coder"]
    goal = project.calls[2]["goal"]
    assert "failing_tests" in goal and "out-of-stock" in goal


def test_tests_go_back_after_the_coders_redraft_left_the_failure_the_same(
        install, tmp_path_factory):
    # covers: DK-900b-1-iii
    # angle: boundary
    stocked = 'assert badge(3) == "in-stock"'
    first = GOOD.replace(stocked, 'open(Path(__file__).parent / "missing" / "x.txt")')
    assert first != GOOD
    project, outcome, _ = _built("samefail", install, tmp_path_factory, tests=[first])

    assert _roles(project) == ["test-writer", "python-coder", "python-coder", "test-writer",
                               "pr-reviewer", "test-breaker"]
    assert "FileNotFoundError" in project.calls[2]["goal"]
    assert "FileNotFoundError" in project.calls[3]["goal"]
    assert _outcomes(project, "green_gate") == ["failed", "failed", "completed"]
    assert outcome.status == "waiting_host", project.record().failure


def test_a_retry_on_the_same_files_sends_nothing_back(install, tmp_path_factory):
    # covers: DK-900b-1-iii
    # angle: boundary
    project, outcome, _ = _differently("differently", install, tmp_path_factory)
    assert outcome.status == "waiting_human", project.record().failure
    before = len(project.calls)

    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
        # the install copy is shared; point it back at this run's log root
        sup._put(project.install / "config" / "knowledge_sink.json",
                 json.dumps({"operational_log_root": str(project.log_root)}))
        sup.scenario(project, patch)
        again = sup.graph().resume_build_run(
            sup.RUN_ID, {"gate_id": GREEN_GATE, "action": "retry"},
            install_root=project.install)

    assert (again.status, again.gate.gate_id) == ("waiting_human", GREEN_GATE)
    assert len(project.calls) == before


def test_a_red_check_that_refuses_the_new_tests_asks_and_a_redraft_continues(
        install, tmp_path_factory):
    # covers: DK-900b-1-iii
    # angle: failure
    project, outcome, _ = _built("redrefused", install, tmp_path_factory,
                                 tests=[BROKEN, _answers.test_file("green")])

    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.gate_id == RED_GATE
    assert _roles(project).count("python-coder") == 1

    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
        sup._put(project.install / "config" / "knowledge_sink.json",
                 json.dumps({"operational_log_root": str(project.log_root)}))
        sup.scenario(project, patch)
        done = sup.graph().resume_build_run(
            sup.RUN_ID, {"gate_id": RED_GATE, "action": "redraft"},
            install_root=project.install)

    assert done.status == "waiting_host", project.record().failure
    writers = [c for c in project.calls if c["role"] == "test-writer"]
    assert "all_new_tests_green_at_baseline" in writers[2]["goal"]
    assert _roles(project).count("python-coder") == 1
