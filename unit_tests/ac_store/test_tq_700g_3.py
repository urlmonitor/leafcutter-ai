"""TQ-700g-3: the shared answer reader treats an unreadable reply as an error, never as no failures."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g3_support as R  # noqa: E402


@pytest.mark.shared_layout_reader
def test_unreadable_replies_give_error_answer_unreadable_with_raw_text_and_never_passed(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-3
    # angle: discrimination
    """Empty, truncated, traceback and a really cut-short step answer each give error/answer_unreadable
    with the raw reply kept; wrong versions: default to passed, drop the raw text, default to failed."""
    replies = R.unreadable_replies(shared_reference_layout, tmp_path)
    assert len(replies) == 4
    for label, reply in replies.items():
        result, _ = R.read(shared_reference_layout, reply)
        R.assert_unreadable(result, reply, label)


@pytest.mark.shared_layout_reader
def test_unreadable_result_has_no_failing_list_and_no_per_test_fields_at_all(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-3
    # angle: discrimination
    """The keys are absent, not empty: an empty failing list is the defect-2 fallback."""
    replies = R.unreadable_replies(shared_reference_layout, tmp_path)
    for label, reply in replies.items():
        result, _ = R.read(shared_reference_layout, reply)
        assert result.get("outcome") == "error", (label, result)
        for banned in R.UNREADABLE_FIELDS_BANNED:
            assert banned not in result, (label, banned, result)
        assert set(result) == {"outcome", "reason", "raw_reply"}, (label, result)


@pytest.mark.shared_layout_reader
def test_well_formed_answer_gives_outcome_failed_with_t1_as_a_typed_entry(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-3
    # angle: criterion
    """A real answer printed by the step for a failing t1 is read back as failed with t1 typed."""
    reply = R.real_failing_reply(shared_reference_layout, tmp_path)
    result, _ = R.read(shared_reference_layout, reply)
    assert result.get("outcome") == "failed", result
    assert result.get("reason") != "answer_unreadable", result
    tests = result.get("tests")
    assert isinstance(tests, list) and len(tests) == 1, result
    entry = tests[0]
    assert isinstance(entry, dict), entry
    assert entry["function"] == "t1" and entry["outcome"] == "failed", entry
    assert "raw_reply" not in result, result


@pytest.mark.shared_layout_reader
def test_regression_catalog_defect_2_malformed_post_merge_reply_becomes_an_empty_failure_list(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-3
    # angle: discrimination
    """Run the step, damage its real reply the way a post-merge run can, read it: error, no list."""
    good = R.real_failing_reply(shared_reference_layout, tmp_path)
    first, _ = R.read(shared_reference_layout, good)
    assert first.get("outcome") == "failed", first
    for label, damaged in (("cut", good[:-5]), ("prefixed", "WARNING: noise\n" + good + "\ntrailer")):
        result, _ = R.read(shared_reference_layout, damaged)
        R.assert_unreadable(result, damaged, label)
        assert "failing_tests" not in result and "tests" not in result, (label, result)
        assert result.get("outcome") != "passed", (label, result)
