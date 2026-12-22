"""TQ-700c-4: a failure on the known-failing list is reported as known_failing, never as passed.

Each test drives the DEPLOYED step from the shared reference layout as a subprocess, over a
throwaway project whose known-failing list (written with yaml.safe_dump) names test_known.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700c4_support as K  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_listed_failure_is_known_failing_with_message_expiry_and_reference(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-4
    # angle: criterion
    """test_known: outcome known_failing, verbatim message, expiry 2027-01-31, ref TICKET-FX-1."""
    answer, _ = K.run(shared_reference_layout, K.make_project(tmp_path / "listed"))
    entry = K.by_name(answer)["test_known"]
    assert entry["outcome"] == "known_failing", entry
    assert K.KNOWN_MESSAGE in (entry["message"] or ""), entry
    assert str(entry.get("expiry")) == K.EXPIRY, entry
    assert K.reference_of(entry) == K.REFERENCE, entry
    # verbatim: identical to the message the same test gives when it is NOT on the list
    plain = K.by_name(K.run(shared_reference_layout,
                            K.make_project(tmp_path / "plain", listed=False))[0])["test_known"]
    assert plain["outcome"] == "failed", plain
    assert entry["message"] == plain["message"]
    # control row: the passing test carries no exemption facts
    ok = K.by_name(answer)["test_ok"]
    assert ok["outcome"] == "passed" and ok.get("expiry") in (None, ""), ok


@pytest.mark.shared_layout_reader
def test_known_failing_test_is_never_reported_as_passed(shared_reference_layout, tmp_path):
    # covers: TQ-700c-4
    # angle: boundary
    """test_known is in no passed set: exactly one passed test, outcome never passed."""
    answer, _ = K.run(shared_reference_layout, K.make_project(tmp_path / "listed"))
    passed = [t["function"] for t in answer["tests"] if t["outcome"] == "passed"]
    assert passed == ["test_ok"], passed
    assert K.by_name(answer)["test_known"]["outcome"] != "passed"
    assert answer["counts"]["passed"] == 1, answer["counts"]
    assert answer["counts"]["known_failing"] == 1, answer["counts"]


@pytest.mark.shared_layout_reader
def test_run_with_only_a_known_failure_and_a_pass_is_passed_with_both_counts(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-4
    # angle: criterion
    """Run outcome passed, exit 0, counts known_failing 1 and passed 1, nothing failed."""
    answer, status = K.run(shared_reference_layout, K.make_project(tmp_path / "listed"))
    assert answer["outcome"] == "passed", answer
    assert answer["reason"] is None, answer
    assert status == S.EXIT_STATUS["passed"]
    counts = answer["counts"]
    assert (counts["known_failing"], counts["passed"], counts["failed"]) == (1, 1, 0), counts


@pytest.mark.shared_layout_reader
def test_unlisted_failure_beside_a_known_failure_makes_the_run_failed(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-4
    # angle: discrimination
    """Wrong versions caught: dropping the on-the-list condition (every failure treated as
    known_failing, run passed) and a gate that always allows (unlisted failure ignored).

    test_marked is an expected failure that is not on the list: it stays xfailed, so a fold that
    calls every expected failure known_failing is caught too. test_known must carry its own list
    entry's facts, so a run that loses them is caught here as well."""
    answer, status = K.run(shared_reference_layout,
                           K.make_project(tmp_path / "mixed", with_new=True, with_marked=True))
    assert answer["outcome"] == "failed", answer
    assert status == S.EXIT_STATUS["failed"]
    counts = answer["counts"]
    assert (counts["known_failing"], counts["failed"], counts["passed"]) == (1, 1, 1), counts
    assert counts["xfailed"] == 1, counts
    named = K.by_name(answer)
    assert named["test_new"]["outcome"] == "failed", named["test_new"]
    assert named["test_known"]["outcome"] == "known_failing", named["test_known"]
    assert named["test_marked"]["outcome"] == "xfailed", named["test_marked"]
    assert str(named["test_known"].get("expiry")) == K.EXPIRY, named["test_known"]
    assert K.reference_of(named["test_known"]) == K.REFERENCE, named["test_known"]
