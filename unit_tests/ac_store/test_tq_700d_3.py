"""TQ-700d-3: a prepared copy older than its source is refused before any test runs.

Every test builds a private workspace (shared_layout_mutator), changes ``templates/scripts/fx_mod.py``
after the copy was prepared and runs the shared test-run step on it as a command.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700d3_support as T  # noqa: E402


@pytest.fixture
def ws(tmp_path):
    return T.private_workspace(tmp_path)


def _stale_answer(ws, rel=T.NEW_REL):
    T.change_source_keeping_old_time(ws)
    proc = T.run_source_step(ws, rel)
    return T.answer_of(proc), proc


@pytest.mark.shared_layout_mutator
def test_stale_prepared_copy_is_refused_layout_stale_and_layout_refused(ws):
    # covers: TQ-700d-3
    # angle: discrimination
    """Wrong versions caught: no check at all, a check that ignores content, or one that judges by
    modification time (the changed source carries an OLD time and the same length)."""
    answer, proc = _stale_answer(ws)
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "layout_stale", answer
    assert answer["layout"] == "refused", answer
    assert proc.returncode == T.S.EXIT_STATUS["error"]
    # a refusal never refreshes unasked: the prepared copy still holds the old content
    assert T.prepared_file(ws, "fx_mod.py").read_text(encoding="utf-8") == T.FX_MOD_ORIGINAL


@pytest.mark.shared_layout_mutator
def test_refusal_names_the_source_file_that_differs(ws):
    # covers: TQ-700d-3
    # angle: criterion
    """The answer's stale_sources is exactly the one repo-relative source that differs."""
    answer, _ = _stale_answer(ws)
    assert answer["layout"] == "refused", answer
    assert answer["stale_sources"] == [T.FX_MOD_REL], answer


@pytest.mark.shared_layout_mutator
def test_no_test_session_is_started_for_a_stale_copy(ws):
    # covers: TQ-700d-3
    # angle: discrimination
    """The sentinel test writes a file only if its body runs; none ran, nothing was reported."""
    answer, _ = _stale_answer(ws)
    assert answer["reason"] == "layout_stale", answer
    assert not T.ran(ws, "ran_new.txt"), "a test session ran against the stale copy"
    assert answer["exit_code"] is None, answer
    assert answer["tests"] == [], answer
    assert answer["collected"] == 0, answer


@pytest.mark.shared_layout_mutator
def test_matching_prepared_copy_is_fresh_names_its_root_and_the_tests_run(ws):
    # covers: TQ-700d-3
    # angle: criterion
    """Control: an untouched copy is fresh, names its root directory, and the one test passes."""
    answer = T.answer_of(T.run_source_step(ws, T.ORIG_REL))
    assert answer["layout"] == "fresh", answer
    copy_root = Path(answer["prepared_copy"])
    assert copy_root.is_dir() and copy_root.is_absolute(), answer
    assert (copy_root / "scripts" / "fx_mod.py").is_file(), answer
    assert copy_root.resolve() == ws.resolve() or ws.resolve() in copy_root.resolve().parents, answer
    assert answer["outcome"] == "passed", answer
    assert [t["outcome"] for t in answer["tests"]] == ["passed"], answer
    assert T.ran(ws, "ran_orig.txt")


@pytest.mark.shared_layout_mutator
def test_project_without_a_prepared_copy_is_fresh_with_prepared_copy_none(tmp_path):
    # covers: TQ-700d-3
    # angle: boundary
    """A project importing its source directly is fresh with prepared_copy none, and still runs."""
    root = T.make_source_only_project(tmp_path / "direct")
    answer = T.answer_of(T.run_source_step(root, "tests/test_direct.py"))
    assert answer["layout"] == "fresh", answer
    assert "prepared_copy" in answer and answer["prepared_copy"] is None, answer
    assert answer["outcome"] == "passed", answer
    assert [t["outcome"] for t in answer["tests"]] == ["passed"], answer


@pytest.mark.shared_layout_mutator
def test_regression_ki_tq_20260831_mutation_probe_lands_in_the_wrong_copy(ws):
    # covers: TQ-700d-3
    # angle: discrimination
    """KI-TQ-20260831: the source is mutated, the tests import the unchanged copy and stay green.

    The test guarding the ORIGINAL behaviour (value() == 1) passes against the unchanged copy; the
    step must not report that as a pass once the source no longer says 1.
    """
    answer, _ = _stale_answer(ws, T.ORIG_REL)
    assert answer["outcome"] != "passed", answer
    assert answer["outcome"] == "error" and answer["reason"] == "layout_stale", answer
    assert "passed" not in [t["outcome"] for t in answer["tests"]], answer
    assert not T.ran(ws, "ran_orig.txt"), "the unchanged copy was tested after the source changed"


@pytest.mark.shared_layout_mutator
def test_deployed_step_refuses_a_stale_prepared_copy_before_any_test_runs(ws):
    # covers: TQ-700d-3
    # angle: reachability
    """Run the run_tests.py deployed into the workspace's own copy; stdout and exit status decide."""
    T.change_source_keeping_old_time(ws)
    proc = T.run_deployed_step(ws, T.NEW_REL)
    answer = T.answer_of(proc)
    assert answer["outcome"] == "error" and answer["reason"] == "layout_stale", answer
    assert answer["layout"] == "refused", answer
    assert proc.returncode == T.S.EXIT_STATUS["error"] != 0
    assert not T.ran(ws, "ran_new.txt")
