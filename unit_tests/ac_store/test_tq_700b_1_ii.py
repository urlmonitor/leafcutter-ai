"""TQ-700b-1-ii: a test that could not run at the base never excuses its failure now.

At base ref B the file tests/test_t5.py cannot be collected (ModuleNotFoundError); at the current
tree t5 fails on an assertion. The base answer is a REAL answer printed by the deployed step for a
tree whose file fails to import, so it holds the real file-level collection_error entry and no
per-test entry for t5.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700b1_support as S  # noqa: E402
import _tq700g1_support as G  # noqa: E402

_FILE = "tests/test_t5.py"
_T5 = f"{_FILE}::test_t5"
_BROKEN = "import module_that_does_not_exist_tq700b1ii\n\n\ndef test_t5():\n    assert True\n"
_FAILING = "def test_t5():\n    assert 1 == 2\n"


def _pair(layout: Path, tmp_path: Path) -> tuple[dict, dict]:
    base_root = G.make_project(tmp_path / "base", {"test_t5.py": _BROKEN})
    cur_root = G.make_project(tmp_path / "cur", {"test_t5.py": _FAILING})
    return (S.real_answer(layout, base_root, "--paths", _FILE),
            S.real_answer(layout, cur_root, "--paths", _FILE))


@pytest.mark.shared_layout_reader
def test_test_that_errored_at_the_base_and_fails_now_is_newly_failing(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-1-ii
    # angle: discrimination
    """Wrong versions caught: a test with no base result sorted already_failing; the base error
    condition dropped; a missing base entry read as failing at base. Control: a test failing
    at a base that really ran stays already_failing, so the two rows differ only in the base."""
    layout = shared_reference_layout
    base, _ = _pair(layout, tmp_path)
    # the base really has a file-level collection_error entry and no per-test entry for t5
    assert [(e["nodeid"], e["reason"]) for e in base["tests"]
            if e["outcome"] == "error"] == [(_FILE, "collection_error")], base["tests"]
    assert _T5 not in [e["nodeid"] for e in base["tests"]]
    # driven through the deployed step (base run made at the base ref), so the red is on its answer
    broken_root = tmp_path / "broken_base"
    sha = S.git_project(broken_root, {"test_t5.py": _BROKEN}, {"test_t5.py": _FAILING})
    got = S.sorted_tests(S.compare_via_step(layout, broken_root, sha, _FILE)[0])[_T5]
    assert got["category"] == "newly_failing", got
    assert got["category"] != "already_failing"
    ran_root = tmp_path / "ran_base"  # control: the base really ran and t5 failed there too
    ran_sha = S.git_project(ran_root, {"test_t5.py": _FAILING},
                            {"test_t5.py": _FAILING + "\n# touched\n"})
    control = S.sorted_tests(S.compare_via_step(layout, ran_root, ran_sha, _FILE)[0])[_T5]
    assert control["category"] == "already_failing", control


@pytest.mark.shared_layout_reader
def test_t5_entry_records_base_error_and_current_failed(shared_reference_layout, tmp_path):
    # covers: TQ-700b-1-ii
    # angle: criterion
    """The base outcome is derived from the file-level entry: error; the current outcome: failed."""
    base, current = _pair(shared_reference_layout, tmp_path)
    got = S.by_node(S.load_compare().compare_runs(base, current))[_T5]
    assert got["base_outcome"] == "error", got
    assert got["current_outcome"] == "failed", got
    assert got["file"] == _FILE


@pytest.mark.shared_layout_reader
def test_comparison_of_an_unrunnable_base_test_is_reachable_from_the_step(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-1-ii
    # angle: reachability
    """The deployed step run as a subprocess with --compare-base prints a comparison in which t5
    is newly_failing, and its exit status follows from that answer's own outcome."""
    root = tmp_path / "proj"
    sha = S.git_project(root, {"test_t5.py": _BROKEN}, {"test_t5.py": _FAILING})
    answer, status = S.compare_via_step(shared_reference_layout, root, sha, _FILE)
    assert answer["comparable"] is True, (answer.get("reason"), answer.get("differing"))
    got = S.by_node(answer)[_T5]
    assert got["category"] == "newly_failing", got
    assert (got["base_outcome"], got["current_outcome"]) == ("error", "failed")
    assert status == G.EXIT_STATUS[answer["outcome"]], (status, answer["outcome"])
