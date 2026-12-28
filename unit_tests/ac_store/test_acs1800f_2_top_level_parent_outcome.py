# Criterion: ACS-1800f-2 - a change to a top-level record says plainly that it has no parent.
"""
Tests for ACS-1800f-2, built from the code-aware test design (three entries).

Each test runs the real writer command as a subprocess:

    python <repo>/scripts/ac_store/ac_record.py set-field --id <ID> --field <FIELD> --value-json <JSON>

The command runs with cwd set to a temporary store that holds frozen byte copies of the
real records, once with LF and once with CRLF line endings. The shared helpers in
unit_tests/ac_store/_ac_record_support.py (frozen, variant, make_store, set_field)
provide the frozen bytes, the line-ending variant, the store layout and the subprocess call.

To make these tests green, the writer must fill the answer key ``parent`` for a landed
change:

- ``{"outcome": "top_level", "id": None, "path": None, "reason": None}`` for a level L0
  record with no explicit parent;
- ``outcome "not_determinable"`` for a record that is not L0, has no explicit parent, and
  whose id yields no parent through derive_parent_id (ACD-1401).

Before this change ``parent`` is null in every answer. Each test therefore asserts that
``parent`` is an object before it reads ``outcome``, so the red result is an assertion and
not an AttributeError.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_SUPPORT_DIR = Path(__file__).resolve().parent
if str(_SUPPORT_DIR) not in sys.path:
    sys.path.insert(0, str(_SUPPORT_DIR))

from _ac_record_support import frozen, make_store, set_field, variant  # noqa: E402

PARENT_OUTCOMES = {"found", "top_level", "not_determinable"}
LINE_ENDINGS = ("lf", "crlf")


def _parent_outcome(answer: dict) -> str:
    """Return answer['parent']['outcome'], asserting first that parent is an object."""
    parent = answer.get("parent")
    assert isinstance(parent, dict), (
        f"answer['parent'] must be an object carrying the parent outcome, got {parent!r}"
    )
    assert "outcome" in parent, f"answer['parent'] has no outcome key: {parent!r}"
    return parent["outcome"]


@pytest.mark.parametrize("ending", LINE_ENDINGS)
def test_cli_top_level_l0_record_change_lands(tmp_path, ending):
    # covers: ACS-1800f-2
    # angle: reachability
    """ACS-1800f-2: the answer reports the change landed.

    Runs the real command as a subprocess on the frozen real L0 record ACS-1800 (readiness
    approved) in a temporary store. It sets readiness to reviewed and expects outcome landed,
    exit status 0, and the new value read back.
    """
    make_store(tmp_path, {"ACS-1800": variant(frozen("ACS-1800"), ending)})

    process, answer = set_field(tmp_path, "ACS-1800", "readiness", "reviewed")

    assert answer["outcome"] == "landed", answer
    assert process.returncode == 0, (process.returncode, answer)
    assert answer["id"] == "ACS-1800"
    assert answer["field"] == "readiness"
    assert answer["value_before"] == "approved"
    assert answer["value_after"] == "reviewed"


@pytest.mark.parametrize("ending", LINE_ENDINGS)
def test_l0_record_answers_parent_outcome_top_level(tmp_path, ending):
    # covers: ACS-1800f-2
    # angle: real_artifact
    """ACS-1800f-2: the answer names the parent outcome as no parent because the record is top-level.

    The test reads parent.outcome from the real answer of a real landed change on the frozen
    byte copy of ACS-1800. That record is level L0 and has no explicit parent, so the
    outcome must be top_level. The writer must fill answer['parent'] for this case.
    """
    make_store(tmp_path, {"ACS-1800": variant(frozen("ACS-1800"), ending)})

    process, answer = set_field(tmp_path, "ACS-1800", "readiness", "reviewed")

    assert answer["outcome"] == "landed", answer
    assert process.returncode == 0, (process.returncode, answer)
    assert _parent_outcome(answer) == "top_level", answer["parent"]


@pytest.mark.parametrize("ending", LINE_ENDINGS)
def test_top_level_outcome_differs_from_the_not_determinable_outcome(tmp_path, ending):
    # covers: ACS-1800f-2
    # angle: discrimination
    """ACS-1800f-2: that outcome value is different from the value used for a parent that is not determinable.

    Both frozen real records go in one store. ACS-1800 is L0 with no parent, so it must give
    top_level. ACD-1401 has no level key and no parent key, and its bare id yields no parent,
    so it must give not_determinable. ACD-1401 already holds readiness reviewed, so the test
    changes its priority from medium to high to get a landed change instead of already_set.

    Wrong versions this test catches:
    - reporting top_level whenever the derivation returns no parent (ACD-1401 would then be
      top_level);
    - collapsing not_determinable into top_level (the two values would be equal).
    """
    make_store(tmp_path, {
        "ACS-1800": variant(frozen("ACS-1800"), ending),
        "ACD-1401": variant(frozen("ACD-1401"), ending),
    })

    top_process, top_answer = set_field(tmp_path, "ACS-1800", "readiness", "reviewed")
    nd_process, nd_answer = set_field(tmp_path, "ACD-1401", "priority", "high")

    assert top_answer["outcome"] == "landed", top_answer
    assert top_process.returncode == 0, (top_process.returncode, top_answer)
    assert nd_answer["outcome"] == "landed", nd_answer
    assert nd_process.returncode == 0, (nd_process.returncode, nd_answer)

    top_outcome = _parent_outcome(top_answer)
    nd_outcome = _parent_outcome(nd_answer)

    assert top_outcome == "top_level", top_answer["parent"]
    assert nd_outcome == "not_determinable", nd_answer["parent"]
    assert top_outcome != nd_outcome
    assert top_outcome in PARENT_OUTCOMES
    assert nd_outcome in PARENT_OUTCOMES
