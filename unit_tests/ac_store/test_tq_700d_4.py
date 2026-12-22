"""TQ-700d-4: a run pointed at a deliberately altered copy reports that copy and repeats exactly.

Each test runs the DEPLOYED ``run_tests.py`` of the shared reference layout as a command on a
hand-made workspace, with ``--code-root`` naming a wrong-version copy outside the workspace.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700d1_support as D  # noqa: E402
import _tq700d4_support as F  # noqa: E402
import _tq700g1_support as S  # noqa: E402


def _run(layout, tmp_path):
    ws = F.make_workspace(tmp_path / "ws")
    copy = F.make_altered_copy(tmp_path / "outside")
    proc = D.run(layout, F.request(ws, F.TEST_REL, copy))
    return ws, copy, proc, S.one_object(proc)


@pytest.mark.shared_layout_reader
def test_run_pointed_at_an_altered_copy_reports_that_copy_as_code_root(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-4
    # angle: criterion
    """The answer's code_root is the named copy, not the workspace."""
    ws, copy, _, answer = _run(shared_reference_layout, tmp_path)
    assert answer["code_root"] == str(copy), answer
    assert answer["code_root"] != str(ws), answer


@pytest.mark.shared_layout_reader
def test_altered_copy_makes_test_value_fail_with_verbatim_message(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-4
    # angle: discrimination
    """Wrong versions caught: the run imports the workspace's own fx_mod (test_value would pass),
    or the code_root is reported while the import path is left alone (still passes)."""
    _, _, proc, answer = _run(shared_reference_layout, tmp_path)
    assert answer["outcome"] == "failed", answer
    assert proc.returncode == S.EXIT_STATUS["failed"]
    tests = [t for t in answer["tests"] if t["nodeid"].endswith("::test_value")]
    assert len(tests) == 1, answer["tests"]
    assert tests[0]["outcome"] == "failed", tests
    assert "assert 0 == 1" in (tests[0]["message"] or ""), tests
    assert [t["outcome"] for t in answer["tests"]] == ["failed"], answer["tests"]


@pytest.mark.shared_layout_reader
def test_workspace_source_and_prepared_copy_are_byte_identical_after_the_run(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-4
    # angle: real_artifact
    """Hash source and prepared copy before and after a real run; they must be equal."""
    ws = F.make_workspace(tmp_path / "ws")
    copy = F.make_altered_copy(tmp_path / "outside")
    watched = [ws / "leafcutter-ai", ws / ".leafcutter"]
    before = [F.snapshot(p) for p in watched]
    assert all(before), "nothing to compare"
    answer = S.one_object(D.run(shared_reference_layout, F.request(ws, F.TEST_REL, copy)))
    assert answer["code_root"] == str(copy), answer  # the run really used the named copy
    assert [F.snapshot(p) for p in watched] == before
    assert (copy / "scripts" / "fx_mod.py").read_text(encoding="utf-8") == F.FX_ALTERED


@pytest.mark.shared_layout_reader
def test_same_request_twice_gives_equal_answers_except_run_id_and_duration(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-4
    # angle: boundary
    """Two identical requests: every field but run_id and duration_seconds is equal."""
    ws = F.make_workspace(tmp_path / "ws")
    copy = F.make_altered_copy(tmp_path / "outside")
    args = F.request(ws, F.TEST_REL, copy)
    first = S.one_object(D.run(shared_reference_layout, args))
    second = S.one_object(D.run(shared_reference_layout, args))
    assert first["code_root"] == str(copy), first
    assert first["outcome"] == "failed", first
    assert first["run_id"] != second["run_id"]
    for answer in (first, second):
        answer.pop("run_id")
        answer.pop("duration_seconds")
    assert first == second
