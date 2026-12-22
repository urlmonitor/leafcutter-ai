"""TQ-700e-4: each failing test's kind is read from what happened in the run, never from a label.

Each integration test executes the DEPLOYED test-run step from the shared reference layout on a
project whose package fxpkg has no submodule fxpkg.totals.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700e4_support as T  # noqa: E402


@pytest.mark.shared_layout_reader
def test_kind_is_assertion_absence_or_not_run_as_observed(shared_reference_layout, tmp_path):
    # covers: TQ-700e-4
    # angle: criterion
    """t_assert is assertion, t_absent (import of fxpkg.totals) is absence, t_skip is not-run."""
    answer = T.answer_of(shared_reference_layout, T.kinds_request(tmp_path))
    assert T.one_entry(answer, "test_assert_after_code_ran")["outcome"] == "failed", answer
    assert T.one_entry(answer, "test_assert_after_code_ran")["kind"] == "assertion", answer
    assert T.one_entry(answer, "test_asserts_the_new_total")["kind"] == "absence", answer
    skipped = T.one_entry(answer, "test_skipped")
    assert (skipped["outcome"], skipped["kind"]) == ("skipped", "not-run"), skipped


@pytest.mark.shared_layout_reader
def test_kind_follows_the_failure_not_the_name_or_docstring(shared_reference_layout, tmp_path):
    # covers: TQ-700e-4
    # angle: discrimination
    """Names and docstrings say assertion for the absent tests and absence for the asserting one.

    Wrong versions caught: kind read from the test name or docstring (the two mislabelled tests
    would swap); the observed-exception condition dropped so every failure reads assertion.
    """
    answer = T.answer_of(shared_reference_layout, T.kinds_request(tmp_path))
    named_assertion = T.one_entry(answer, "test_asserts_the_new_total")
    assert "total" in named_assertion["function"] and named_assertion["kind"] == "absence", answer
    attr = T.one_entry(answer, "test_attribute_lookup_before_code_ran")
    assert attr["kind"] == "absence", attr
    assert "AttributeError" in (attr["message"] or ""), attr
    # control row: named for an import error, but a real assertion failure after code ran
    labelled = T.one_entry(answer, "test_names_an_import_error_but_asserts")
    assert labelled["outcome"] == "failed" and labelled["kind"] == "assertion", labelled
    kinds = sorted(t["kind"] for t in answer["tests"] if t["outcome"] == "failed")
    assert kinds == ["absence", "absence", "assertion", "assertion"], answer


@pytest.mark.shared_layout_reader
def test_passed_test_carries_no_kind(shared_reference_layout, tmp_path):
    # covers: TQ-700e-4
    # angle: boundary
    """A passed entry has kind null or no kind key (exactly one passed test in the file)."""
    answer = T.answer_of(shared_reference_layout, T.kinds_request(tmp_path))
    passed = [t for t in answer["tests"] if t["outcome"] == "passed"]
    assert [t["nodeid"].rsplit("::", 1)[-1] for t in passed] == ["test_passes"], answer
    assert passed[0].get("kind") is None, passed[0]
