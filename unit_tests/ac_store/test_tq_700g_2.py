"""TQ-700g-2: each per-test entry carries every fact a later proof needs.

Drives the DEPLOYED step (shared reference layout) as a subprocess on a project with t_pass,
t_fail (fails with ``assert 1 == 2``) and the parametrised t_param, all covering FX-100a-1.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402
import _tq700g2_support as G  # noqa: E402


def _failing_answer(layout: Path, tmp_path: Path) -> dict:
    root = G.project(tmp_path, "test_fx.py", G.FX_FAILING)
    answer, _ = G.run(layout, root, "tests/test_fx.py")
    return answer


@pytest.mark.shared_layout_reader
def test_each_per_test_entry_holds_the_eight_named_fields(shared_reference_layout, tmp_path):
    # covers: TQ-700g-2
    # angle: criterion
    """Every entry holds nodeid, file, function, case_id, outcome, kind, covers and message."""
    answer = _failing_answer(shared_reference_layout, tmp_path)
    tests = G.tests_of(answer)
    assert len(tests) == 4, [t.get("nodeid") for t in tests]
    for entry in tests:
        missing = [f for f in G.EIGHT_FIELDS if f not in entry]
        assert not missing, (entry, missing)
        assert entry["file"].endswith("tests/test_fx.py"), entry
        assert G.FX in G.cover_ids(entry), entry
    assert {t["function"] for t in tests} == {"t_pass", "t_fail", "t_param"}
    assert {t["outcome"] for t in tests} == {"passed", "failed"}


@pytest.mark.shared_layout_reader
def test_case_id_is_null_for_plain_tests_and_a_and_b_for_the_parametrised_pair(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-2
    # angle: boundary
    """t_pass and t_fail have case_id null; the two t_param entries have "a" and "b"."""
    answer = _failing_answer(shared_reference_layout, tmp_path)
    for name in ("t_pass", "t_fail"):
        entries = G.by_function(answer, name)
        assert len(entries) == 1, (name, entries)
        assert entries[0]["case_id"] is None, entries[0]
    params = G.by_function(answer, "t_param")
    assert sorted(e["case_id"] for e in params) == ["a", "b"], params
    assert len({e["nodeid"] for e in params}) == 2, params


@pytest.mark.shared_layout_reader
def test_failure_message_is_verbatim_and_a_passed_message_is_null(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-2
    # angle: criterion
    """t_fail's message holds "assert 1 == 2" verbatim; every passed entry's message is null."""
    answer = _failing_answer(shared_reference_layout, tmp_path)
    failed = G.by_function(answer, "t_fail")[0]
    assert failed["outcome"] == "failed", failed
    assert isinstance(failed["message"], str) and "assert 1 == 2" in failed["message"], failed
    for entry in G.by_function(answer, "t_pass") + G.by_function(answer, "t_param"):
        assert entry["outcome"] == "passed", entry
        assert entry["message"] is None, entry


@pytest.mark.shared_layout_reader
def test_failed_entry_carries_traceback_tail_and_a_rerun_command_that_reports_only_it(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-2
    # angle: real_artifact
    """traceback_tail is real pytest text; rerun_command, fed back to the step, reports only t_fail."""
    root = G.project(tmp_path, "test_fx.py", G.FX_FAILING)
    answer, _ = G.run(shared_reference_layout, root, "tests/test_fx.py")
    failed = G.by_function(answer, "t_fail")[0]

    tail = failed.get("traceback_tail")
    text = "\n".join(tail) if isinstance(tail, list) else tail
    assert isinstance(text, str) and text.strip(), f"traceback_tail missing: {failed}"
    assert "assert 1 == 2" in text, text
    assert len(text.splitlines()) <= 40, "traceback_tail must be the LAST lines, not the whole report"

    # Same key set on every entry (null where inapplicable); passed entries carry neither value.
    for entry in G.tests_of(answer):
        assert "traceback_tail" in entry and "rerun_command" in entry, entry
        if entry["outcome"] == "passed":
            assert entry["traceback_tail"] is None and entry["rerun_command"] is None, entry

    args = G.rerun_args(failed)
    assert "--test-root" in args, args
    assert failed["nodeid"] in args, args
    proc = S.run_step(shared_reference_layout, args)
    rerun = S.one_object(proc)
    assert [t["nodeid"] for t in rerun["tests"]] == [failed["nodeid"]], rerun["tests"]
    assert rerun["tests"][0]["outcome"] == "failed", rerun["tests"]


@pytest.mark.shared_layout_reader
def test_consumer_decides_every_case_covering_fx_100a_1_passed_from_the_answer_alone(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-2
    # angle: seam
    """The real answer feeds a consumer that decides false while t_fail fails and true once it passes."""
    root = G.project(tmp_path, "test_fx.py", G.FX_FAILING)
    red, _ = G.run(shared_reference_layout, root, "tests/test_fx.py")
    assert G.every_case_covering_passed(red, G.FX) is False, red["tests"]
    blocking = [t for t in G.tests_of(red) if t["outcome"] != "passed"]
    assert [t["function"] for t in blocking] == ["t_fail"], blocking
    assert blocking[0].get("rerun_command"), "a blocking entry must say how to re-run it"

    (root / "tests" / "test_fx.py").write_text(G.FX_FIXED, encoding="utf-8")
    green, _ = G.run(shared_reference_layout, root, "tests/test_fx.py")
    assert len(G.tests_of(green)) == 4, green["tests"]
    assert G.every_case_covering_passed(green, G.FX) is True, green["tests"]
