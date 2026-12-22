"""TQ-700a-3-i: a requested test in a file that will not load is told apart from one that does not exist.

The DEPLOYED step runs as a subprocess on a workspace where tests/test_broken.py imports
``mypkg.missing`` and tests/test_fx.py::test_gone is defined by no file.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700a3_support as A  # noqa: E402


@pytest.mark.shared_layout_reader
def test_requested_test_in_unloadable_file_is_error_collection_error_with_verbatim_line(
        shared_reference_layout, tmp_path):
    # covers: TQ-700a-3-i
    # angle: failure
    """test_a: outcome error, kind not-run, reason collection_error, verbatim ModuleNotFoundError line."""
    answer = A.answer_of(Path(shared_reference_layout), A.broken_and_missing_request(tmp_path))
    entry = A.only_entry(answer, A.BROKEN_A)
    assert entry["outcome"] == "error", entry
    assert entry["kind"] == "not-run", entry
    assert entry.get("reason") == "collection_error", entry
    assert A.VERBATIM in (entry.get("message") or "").splitlines()[-5:] or A.VERBATIM in (
        entry.get("message") or ""), entry


@pytest.mark.shared_layout_reader
def test_requested_test_no_file_defines_is_not_run_not_collected(shared_reference_layout, tmp_path):
    # covers: TQ-700a-3-i
    # angle: failure
    """test_gone: outcome not-run with reason not_collected, beside the broken file."""
    answer = A.answer_of(Path(shared_reference_layout), A.broken_and_missing_request(tmp_path))
    entry = A.only_entry(answer, A.GONE)
    assert entry["outcome"] == "not-run", entry
    assert entry.get("reason") == "not_collected", entry


@pytest.mark.shared_layout_reader
def test_both_entries_present_and_carry_different_reasons(shared_reference_layout, tmp_path):
    # covers: TQ-700a-3-i
    # angle: discrimination
    """Neither entry omitted; reasons differ.

    Wrong versions caught: both requested ids get not_collected; the collection_error condition dropped
    (the broken file's test reported as not_collected or left out).
    """
    answer = A.answer_of(Path(shared_reference_layout), A.broken_and_missing_request(tmp_path))
    broken = A.only_entry(answer, A.BROKEN_A)
    gone = A.only_entry(answer, A.GONE)
    assert broken.get("reason") == "collection_error", broken
    assert gone.get("reason") == "not_collected", gone
    assert broken["reason"] != gone["reason"]
    # A requested node id that was not collected decides the run reason above (missing ids outrank
    # everything), so the run-level collection_error condition is checked on a request for the
    # broken file itself: there nothing requested is missing and the load error must decide the run,
    # never fall through to an ordinary test error.
    alone = A.answer_of(Path(shared_reference_layout), A.broken_file_request(tmp_path / "alone"))
    assert (alone["outcome"], alone["reason"]) == ("error", "collection_error"), alone


@pytest.mark.shared_layout_reader
def test_step_cli_tells_unloadable_file_from_missing_test(shared_reference_layout, tmp_path):
    # covers: TQ-700a-3-i
    # angle: reachability
    """The deployed step's printed answer carries both reasons, and the run outcome is consumed as error."""
    import _tq700g1_support as S

    proc = S.run_step(shared_reference_layout, A.broken_and_missing_request(tmp_path))
    answer = S.one_object(proc)
    reasons = {t["nodeid"]: t.get("reason") for t in answer["tests"]}
    assert reasons.get(A.BROKEN_A) == "collection_error", answer["tests"]
    assert reasons.get(A.GONE) == "not_collected", answer["tests"]
    assert answer["outcome"] == "error", answer
    assert proc.returncode == S.EXIT_STATUS["error"], proc.returncode
