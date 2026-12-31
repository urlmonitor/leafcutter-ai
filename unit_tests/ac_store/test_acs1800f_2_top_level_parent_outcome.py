# Criterion: ACS-1800f-2 - a change to a top-level record says plainly that it has no parent.
"""
Tests for ACS-1800f-2: the ``parent`` part of a landed answer.

The first three tests come from the code-aware test design; the later ones pin the answer's
shape and how a parent id that has no record is reported.

Each test runs the real writer command as a subprocess:

    python <repo>/scripts/ac_store/ac_record.py set-field --id <ID> --field <FIELD> --value-json <JSON>

The command runs with cwd set to a temporary store that holds frozen byte copies of the
real records, once with LF and once with CRLF line endings. The shared helpers in
unit_tests/ac_store/_ac_record_support.py (frozen, variant, make_store, set_field)
provide the frozen bytes, the line-ending variant, the store layout and the subprocess call.

The writer answers the key ``parent`` for a landed change as follows:

- ``{"outcome": "top_level", "id": None, "path": None, "reason": None}`` for a level L0
  record with no explicit parent;
- ``outcome "not_determinable"``, null id and path and a reason sentence, for a record that
  is not L0, has no explicit parent, and whose id yields no parent through
  derive_parent_id (ACD-1401);
- ``outcome "not_determinable"`` with ``id`` set to the parent looked for, for a record whose
  explicit parent, or whose id-derived parent, has no record in the store. Since ACS-1800f-1
  (merged 2026-12-31) a parent that has a record answers ``found``; before it these cases
  answered ``parent: null``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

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
    outcome must be top_level.
    """
    make_store(tmp_path, {"ACS-1800": variant(frozen("ACS-1800"), ending)})

    process, answer = set_field(tmp_path, "ACS-1800", "readiness", "reviewed")

    assert answer["outcome"] == "landed", answer
    assert process.returncode == 0, (process.returncode, answer)
    assert _parent_outcome(answer) == "top_level", answer["parent"]
    # No parent to stage: the commit step's list holds the changed record alone.
    assert len(answer["stage"]) == 1 and answer["stage"][0].endswith("/ACS-1800.yaml"), answer["stage"]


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


def _landed_parent(root: Path, ac_id: str, field: str, value: str) -> object:
    """Make one landed change through the command and return the answer's ``parent``."""
    process, answer = set_field(root, ac_id, field, value)
    assert answer["outcome"] == "landed", answer
    assert process.returncode == 0, (process.returncode, answer)
    assert "parent" in answer, answer
    return answer["parent"]


@pytest.mark.parametrize("ending", LINE_ENDINGS)
def test_top_level_parent_object_has_exactly_four_keys_with_nulls(tmp_path, ending):
    # covers: ACS-1800f-2
    # angle: criterion
    """ACS-1800f-2: for top_level the object is exactly outcome, id, path, reason; the last three null."""
    make_store(tmp_path, {"ACS-1800": variant(frozen("ACS-1800"), ending)})

    parent = _landed_parent(tmp_path, "ACS-1800", "readiness", "reviewed")

    assert parent == {"outcome": "top_level", "id": None, "path": None, "reason": None}


@pytest.mark.parametrize("ending", LINE_ENDINGS)
def test_not_determinable_parent_object_has_four_keys_and_a_reason_sentence(tmp_path, ending):
    # covers: ACS-1800f-2
    # angle: criterion
    """ACS-1800f-2: for not_determinable the keys are the same four; id and path null, reason a sentence.

    The exact reason text belongs to ACS-1800f-3, so only its form and the record's id are pinned.
    """
    make_store(tmp_path, {"ACD-1401": variant(frozen("ACD-1401"), ending)})

    parent = _landed_parent(tmp_path, "ACD-1401", "priority", "high")

    assert isinstance(parent, dict), parent
    assert set(parent) == {"outcome", "id", "path", "reason"}, parent
    assert parent["outcome"] == "not_determinable", parent
    assert parent["id"] is None, parent
    assert parent["path"] is None, parent
    reason = parent["reason"]
    assert isinstance(reason, str), parent
    assert "ACD-1401" in reason, parent
    assert len(reason.split()) > 3 and reason.endswith("."), parent


@pytest.mark.parametrize("ending", LINE_ENDINGS)
@pytest.mark.parametrize(
    ("ac_id", "field", "value"),
    [("ACS-1800", "readiness", "reviewed"), ("ACD-1401", "priority", "high")],
)
def test_record_with_a_missing_explicit_parent_is_not_determinable_naming_it(tmp_path, ac_id, field, value, ending):
    # covers: ACS-1800f-2
    # angle: discrimination
    """ACS-1800f-2: a record that names a parent with no record is neither top_level nor parentless.

    The frozen real bytes get one ``parent`` line written by yaml.safe_dump. Without that line
    ACS-1800 answers top_level and ACD-1401 the no-parent not_determinable (id null), so only
    the explicit field can make the answer name ACS-1700 (ACS-1800f-1-i: the field wins).
    """
    parent_line = yaml.safe_dump({"parent": "ACS-1700"}).encode("utf-8")
    make_store(tmp_path, {ac_id: variant(frozen(ac_id) + parent_line, ending)})

    parent = _landed_parent(tmp_path, ac_id, field, value)

    assert isinstance(parent, dict), parent
    assert parent["outcome"] == "not_determinable", parent
    assert parent["id"] == "ACS-1700", parent
    assert parent["path"] is None, parent
    assert "ACS-1700" in (parent["reason"] or ""), parent


@pytest.mark.parametrize("ending", LINE_ENDINGS)
def test_record_whose_id_gives_a_missing_parent_is_not_determinable_naming_it(tmp_path, ending):
    # covers: ACS-1800f-2
    # angle: discrimination
    """ACS-1800f-2: a non-L0 record whose id yields a parent with no record is not top_level.

    The frozen real ACS-200e is level L2, has no parent key, and its id yields ACS-200, which
    is not in the store. The answer names ACS-200 as the parent looked for, not found.
    """
    make_store(tmp_path, {"ACS-200e": variant(frozen("ACS-200e"), ending)})

    parent = _landed_parent(tmp_path, "ACS-200e", "readiness", "reviewed")

    assert isinstance(parent, dict), parent
    assert parent["outcome"] == "not_determinable", parent
    assert parent["id"] == "ACS-200", parent
    assert parent["path"] is None, parent
