"""
MODULE: unit_tests/ac_store/test_acs_1800d_2.py
GOAL: Red tests for ACS-1800d-2 - requirement-defining fields change only with accepted
    evidence of a requirement-defining role (a signed grant).  Fixture: frozen real record
    ACS-200e, LF and CRLF; grants are signed with the writer's own sign_grant under a
    temporary key reached through the test-owned seam runner.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800d_support import (  # noqa: E402
    NAMES, SIX, answer_of, evidence_args, install_key, load, make_grant, one, refusal_names, run_cli, seam_run,
    set_args,
)

NEW_TITLE = "A title the product owner granted"


def _six(tmp_path: Path, name: str):
    path, raw = one(tmp_path, "ACS-200e", name)
    results = []
    for field, value in SIX:
        proc = run_cli(tmp_path, *set_args("ACS-200e", field, value))
        results.append((field, answer_of(proc), proc.returncode, path.read_bytes()))
    return path, raw, results


@pytest.mark.parametrize("name", NAMES)
def test_six_protected_changes_without_evidence_are_each_refused_naming_field_and_authority(tmp_path, name):
    # covers: ACS-1800d-2
    # angle: discrimination
    """AC-1: each of the six requests, with no evidence, is refused_no_authority naming field and authority.

    Wrong versions caught: dropping any one of the six conditions; a gate that always allows.
    """
    _path, _raw, results = _six(tmp_path, name)
    assert len(results) == 6
    for field, answer, code, _bytes in results:
        assert answer["outcome"] == "refused_no_authority", (field, answer)
        assert refusal_names(answer, field, "requirement"), (field, answer)
        assert code == 2, (field, code)


@pytest.mark.parametrize("name", NAMES)
def test_file_is_byte_identical_after_all_six_refusals(tmp_path, name):
    # covers: ACS-1800d-2
    # angle: real_artifact
    """AC-1: one byte comparison of the record after all six requests."""
    path, raw, results = _six(tmp_path, name)
    assert all(a["outcome"] == "refused_no_authority" for _f, a, _c, _b in results), [a for _f, a, _c, _b in results]
    assert path.read_bytes() == raw


def _granted(tmp_path: Path, name: str):
    path, raw = one(tmp_path, "ACS-200e", name)
    key, specs = install_key(tmp_path)
    grant = make_grant(key, load(raw), kind="requirement_defining", record_id="ACS-200e", field="title",
                       role="product-owner", channel="graph_stage")
    proc = seam_run(tmp_path, specs, *set_args("ACS-200e", "title", NEW_TITLE, *evidence_args(grant)))
    return path, raw, proc


@pytest.mark.parametrize("name", NAMES)
def test_title_with_a_valid_requirement_defining_grant_lands(tmp_path, name):
    # covers: ACS-1800d-2
    # angle: reachability
    """AC-2: a valid signed grant, passed as --evidence-json to the real command, lands the title change."""
    _path, _raw, proc = _granted(tmp_path, name)
    answer = answer_of(proc)
    assert answer["outcome"] == "landed", answer
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize("name", NAMES)
def test_granted_title_is_the_loaded_value_requested(tmp_path, name):
    # covers: ACS-1800d-2
    # angle: criterion
    """AC-2: the title loaded from the file after the granted change equals the requested value."""
    path, _raw, proc = _granted(tmp_path, name)
    assert answer_of(proc)["outcome"] == "landed"
    assert load(path.read_bytes())["title"] == NEW_TITLE
