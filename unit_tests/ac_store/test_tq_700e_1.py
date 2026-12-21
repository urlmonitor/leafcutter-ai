"""TQ-700e-1: every run ends in one of four named outcomes; an empty selection is an error.

The step under test (``scripts/ac_store/run_tests.py`` plus ``_rt_outcomes.py``) does not exist
yet. Each test drives the DEPLOYED step from the shared reference layout as a subprocess; the
command line it must accept is documented in ``_tq700g1_support``.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402
from tests.conftest import load_fixture  # noqa: E402

_AC_ID = "ZZ-70001a-1"
_ROWS = load_fixture("tq_700e_1/table_rows")


def _ac_request(tmp_path: Path) -> list[str]:
    root = S.make_project(tmp_path / "proj", {"test_other.py": S.PASSING})
    store = S.make_ac_store(tmp_path, _AC_ID)
    return ["--test-root", str(root), "--ac-root", str(store), "--ac-ids", _AC_ID]


def _answer(layout: Path, args: list[str], **kw) -> tuple[dict, int]:
    proc = S.run_step(layout, args, **kw)
    return S.one_object(proc), proc.returncode


@pytest.mark.shared_layout_reader
def test_selection_that_finds_no_tests_is_error_empty_selection_collected_zero(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-1
    # angle: discrimination
    """An AC id whose AC links no test gives error / empty_selection / collected 0.

    Wrong versions caught: the fix reverted (empty set reported passed); the empty-selection
    condition dropped (outcome falls to passed or to some other reason).
    """
    answer, status = _answer(shared_reference_layout, _ac_request(tmp_path))
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "empty_selection", answer
    assert answer["collected"] == 0
    assert status == S.EXIT_STATUS["error"]
    # the same answer when the selection reaches pytest and pytest collects nothing: a path
    # request to a file that holds no tests must also say empty_selection, not nothing_ran
    bare = S.make_project(tmp_path / "bare", {"test_none.py": S.NO_TESTS})
    by_path, _ = _answer(shared_reference_layout, S.path_request(bare, "tests/test_none.py"))
    assert (by_path["outcome"], by_path["reason"], by_path["collected"]) == (
        "error", "empty_selection", 0), by_path
    # control row: a request that does reach a test is NOT an empty selection
    control = S.path_request(tmp_path / "proj", "tests/test_other.py")
    ok, _ = _answer(shared_reference_layout, control)
    assert ok["outcome"] == "passed" and ok["collected"] == 1, ok


@pytest.mark.shared_layout_reader
def test_empty_selection_is_never_reported_passed(shared_reference_layout, tmp_path):
    # covers: TQ-700e-1
    # angle: discrimination
    """No request form (AC id, path, whole suite) may turn an empty selection into passed.

    Wrong versions caught: an empty selection counts as passed in one request form only.
    """
    empty = S.make_project(tmp_path / "empty", {"test_none.py": S.NO_TESTS})
    forms = {
        "ac_id": _ac_request(tmp_path),
        "paths": S.path_request(empty, "tests/test_none.py"),
        "suite": ["--test-root", str(empty)],
    }
    for name, args in forms.items():
        answer, _ = _answer(shared_reference_layout, args)
        assert answer["outcome"] != "passed", (name, answer)
        assert answer["outcome"] == "error", (name, answer)
        assert answer["reason"] == "empty_selection", (name, answer)


@pytest.mark.shared_layout_reader
def test_every_answer_has_one_of_four_outcomes_and_a_reason_unless_passed(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-1
    # angle: boundary
    """Across passed, failed, empty, cut-short and malformed requests: closed vocabulary."""
    seen = set()
    for kind in ("passed", "failed", "error", "incomplete"):
        args, expected = S.request_for(kind, tmp_path / kind)
        answer, _ = _answer(shared_reference_layout, args)
        assert answer["outcome"] in S.OUTCOMES, answer
        assert answer["outcome"] == expected, (kind, answer)
        seen.add(answer["outcome"])
        if answer["outcome"] == "passed":
            assert answer["reason"] is None, answer
        else:
            assert isinstance(answer["reason"], str) and answer["reason"], (kind, answer)
    malformed, _ = _answer(shared_reference_layout, ["--frobnicate"])
    assert malformed["outcome"] in S.OUTCOMES and malformed["outcome"] != "passed"
    assert malformed["reason"]
    assert seen == S.OUTCOMES


@pytest.mark.shared_layout_reader
def test_passed_requires_completion_one_result_and_no_failure_or_error(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-1
    # angle: discrimination
    """Each of the three pass conditions is needed; precedence incomplete>error>failed>passed.

    Wrong versions caught: dropping the completed condition (cut-short run read as passed),
    the at-least-one-result condition (all-skipped run read as passed), the no-failure-or-error
    condition (a mixed run read as passed), or a gate that always allows.
    """
    layout = shared_reference_layout
    complete, _ = _answer(layout, S.path_request(
        S.make_project(tmp_path / "a", {"test_a.py": S.PASSING}), "tests/test_a.py"))
    assert complete["outcome"] == "passed" and complete["reason"] is None, complete

    cut, _ = _answer(layout, S.request_for("incomplete", tmp_path / "b")[0])
    assert cut["outcome"] == "incomplete", cut

    no_result = S.make_project(tmp_path / "c", {
        "test_c.py": "import pytest\n\n\n@pytest.mark.skip(reason='x')\ndef test_c():\n    pass\n"})
    nothing, _ = _answer(layout, S.path_request(no_result, "tests/test_c.py"))
    assert nothing["outcome"] == "error" and nothing["reason"] == "nothing_ran", nothing

    mixed_fail = S.make_project(tmp_path / "d", {"test_d.py": S.PASSING + "\n\n" + S.FAILING})
    failed, _ = _answer(layout, S.path_request(mixed_fail, "tests/test_d.py"))
    assert failed["outcome"] == "failed", failed

    broken_fixture = (
        "import pytest\n\n\n@pytest.fixture\ndef boom():\n    raise RuntimeError('x')\n\n\n"
        "def test_e(boom):\n    pass\n")
    mixed_error = S.make_project(tmp_path / "e", {"test_e.py": S.PASSING + "\n\n" + broken_fixture})
    errored, _ = _answer(layout, S.path_request(mixed_error, "tests/test_e.py"))
    assert errored["outcome"] == "error", errored

    both = S.make_project(tmp_path / "f", {"test_f.py": S.FAILING + "\n\n" + broken_fixture})
    precedence, _ = _answer(layout, S.path_request(both, "tests/test_f.py"))
    assert precedence["outcome"] == "error", ("error outranks failed", precedence)


def _project_for_row(root: Path, row: dict) -> Path:
    ini = "[pytest]\n"
    known = row["known_failing_test"]
    if known:
        ini = "[pytest]\npythonpath = .\naddopts = -p scripts.ac_store.known_failing_tests\n"
    project = S.make_project(root, row["files"], ini=ini)
    if known:
        plugin_dir = project / "scripts" / "ac_store"
        plugin_dir.mkdir(parents=True)
        (project / "scripts" / "__init__.py").write_text("", encoding="utf-8")
        (plugin_dir / "__init__.py").write_text("", encoding="utf-8")
        shutil.copy(S.PLUGIN_SRC, plugin_dir / "known_failing_tests.py")
        config = project / "config"
        config.mkdir()
        entry = {"test": known, "ticket_ref": "ZZ-1", "expiry": "2999-01-01"}
        (config / "known_failing_tests.yaml").write_text(
            yaml.safe_dump({"entries": [entry]}), encoding="utf-8")
    return project


@pytest.mark.shared_layout_reader
@pytest.mark.parametrize("row", _ROWS, ids=[r["row"] for r in _ROWS])
def test_each_per_test_outcome_affects_the_run_outcome_as_the_table_states(
        shared_reference_layout, tmp_path, row):
    # covers: TQ-700e-1
    # angle: boundary
    """One case per table row: the per-test outcome reported and its effect on the run."""
    project = _project_for_row(tmp_path / "proj", row)
    answer, _ = _answer(shared_reference_layout, S.path_request(project, row["request"]))
    assert answer["outcome"] == row["expect_outcome"], (row["row"], answer)
    if row["expect_reason"] is not None:
        assert answer["reason"] == row["expect_reason"], (row["row"], answer)
    if row["expect_outcome"] == "passed":
        assert answer["reason"] is None
    reported = {t["outcome"] for t in answer["tests"]}
    assert row["expect_test_outcome"] in reported, (row["row"], answer["tests"])


@pytest.mark.shared_layout_reader
def test_regression_catalog_defect_5_quick_fix_empty_related_set_reported_passed(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-1
    # angle: discrimination
    """Catalog section 3 defect 5, empty-set half: quick-fix reports an empty set as passed.

    Executes the step with an empty related-test set (an AC that links nothing, and a file
    that defines nothing) and asserts error, never passed. Wrong versions caught: the fix
    reverted; the empty selection condition dropped.

    The project also holds a passing test the AC does not link: an AC request that
    selects nothing must never fall through to running what it did not ask for, so
    dropping the empty selection condition shows up as a passed (or non-empty) answer.
    """
    root = S.make_project(tmp_path / "proj", {"test_none.py": S.NO_TESTS, "test_unlinked.py": S.PASSING})
    store = S.make_ac_store(tmp_path, _AC_ID)
    args = ["--test-root", str(root), "--ac-root", str(store), "--ac-ids", _AC_ID]
    answer, status = _answer(shared_reference_layout, args)
    assert answer["outcome"] == "error" and answer["reason"] == "empty_selection", answer
    assert status != 0
    by_path, status = _answer(shared_reference_layout, S.path_request(root, "tests/test_none.py"))
    assert by_path["outcome"] == "error" and by_path["reason"] == "empty_selection", by_path
    assert status != 0
