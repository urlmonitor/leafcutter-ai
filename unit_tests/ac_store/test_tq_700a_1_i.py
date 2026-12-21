"""TQ-700a-1-i: an AC-scoped run includes the AC's linked manual tests, and only those.

Drives the DEPLOYED step from the shared reference layout as a subprocess on a workspace whose
pytest.ini deselects ``*_MANUAL`` tests by default (the repository's own plugin and addopts).
Each manual test writes a sentinel file only when it really runs.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700a1_support as W  # noqa: E402

PROBE = "tests/test_fx.py::test_manual_probe_MANUAL"
ONE = "tests/test_fx.py::test_one"
OTHER = "tests/test_fx.py::test_other_manual_MANUAL"


def _by_node(answer: dict) -> dict:
    return {t["nodeid"]: t for t in answer["tests"]}


@pytest.mark.shared_layout_reader
def test_ac_scoped_run_includes_linked_manual_test_with_real_result(shared_reference_layout, tmp_path):
    # covers: TQ-700a-1-i
    # angle: criterion
    """AC-id request returns real passed results for the linked manual probe and for test_one.

    Wrong versions caught: no opt-in (the probe is deselected, no entry, sentinel absent); an
    entry reported without the test having run (sentinel absent).
    """
    root, store, sentinels = W.manual_workspace(tmp_path)
    answer = W.answer_of(shared_reference_layout, W.ac_request(root, store))
    results = _by_node(answer)
    assert PROBE in results and ONE in results, sorted(results)
    assert results[PROBE]["outcome"] == "passed", results[PROBE]
    assert results[ONE]["outcome"] == "passed", results[ONE]
    assert (sentinels / "probe_ran").is_file(), "the probe has a result but never ran"
    assert answer["outcome"] == "passed", answer


@pytest.mark.shared_layout_reader
def test_unlinked_manual_test_is_not_run_and_not_in_answer(shared_reference_layout, tmp_path):
    # covers: TQ-700a-1-i
    # angle: criterion
    """test_other_manual_MANUAL writes a sentinel only if it runs; sentinel absent, no entry.

    Wrong versions caught: an opt-in widened to every manual test (``-m manual`` alone, no ``-k``
    naming the linked functions). Control: the linked probe in the same run did run.
    """
    root, store, sentinels = W.manual_workspace(tmp_path)
    answer = W.answer_of(shared_reference_layout, W.ac_request(root, store))
    assert (sentinels / "probe_ran").is_file(), "control: the linked manual test must have run"
    assert not (sentinels / "other_ran").exists(), "the unlinked manual test ran"
    assert OTHER not in W.result_ids(answer), answer["tests"]
    assert OTHER not in answer["scope"]["nodeids"], answer["scope"]
    assert answer["collected"] == 2, answer


@pytest.mark.shared_layout_reader
def test_full_suite_request_keeps_default_deselection_of_manual_tests(shared_reference_layout, tmp_path):
    # covers: TQ-700a-1-i
    # angle: criterion
    """A full-suite request does not run the probe (sentinel absent, no entry).

    Wrong versions caught: the AC-scoped opt-in leaked into the full-suite run (a global ``-m``
    override). Control: the unmarked test_one still ran and passed.
    """
    root, store, sentinels = W.manual_workspace(tmp_path)
    answer = W.answer_of(shared_reference_layout, W.full_request(root, store))
    results = _by_node(answer)
    assert results[ONE]["outcome"] == "passed", results
    assert not (sentinels / "probe_ran").exists(), "the probe ran in a full-suite request"
    assert not (sentinels / "other_ran").exists()
    assert PROBE not in results and OTHER not in results, sorted(results)
    assert answer["scope"]["kind"] == "full", answer["scope"]


@pytest.mark.shared_layout_reader
def test_step_cli_runs_an_ac_scoped_request_with_manual_opt_in(shared_reference_layout, tmp_path):
    # covers: TQ-700a-1-i
    # angle: reachability
    """The deployed run_tests.py as a subprocess: its exit status and answer consume the opt-in.

    The linked manual test fails here, so a step that never ran it could not exit 1 / failed:
    the result reaches the answer's outcome and the process exit status.
    """
    root, store, sentinels = W.manual_workspace(tmp_path)
    failing = root / "tests" / "test_fx.py"
    failing.write_text(
        failing.read_text(encoding="utf-8").replace(
            'write_text("ran", encoding="utf-8")\n    assert True\n\n\ndef test_other',
            'write_text("ran", encoding="utf-8")\n    assert False, "probe failed"\n\n\ndef test_other'),
        encoding="utf-8")
    proc = W.S.run_step(shared_reference_layout, W.ac_request(root, store))
    answer = W.S.one_object(proc)
    assert (sentinels / "probe_ran").is_file()
    assert _by_node(answer)[PROBE]["outcome"] == "failed", answer["tests"]
    assert answer["outcome"] == "failed", answer
    assert proc.returncode == W.S.EXIT_STATUS["failed"]
