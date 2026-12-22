"""
MODULE: unit_tests/ac_store/test_acs_1800d_3.py
GOAL: Red tests for ACS-1800d-3 - a requirement becomes approved only with evidence of a
    person's approval.  Fixture: frozen real record ACS-1700e-3-i (readiness draft), LF and
    CRLF; grants are signed with the writer's own sign_grant under a temporary key.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800d_support import (  # noqa: E402
    NAMES, answer_of, evidence_args, install_key, load, make_grant, one, refusal_names, run_cli, seam_run, set_args,
)

ID = "ACS-1700e-3-i"


def _approval(key: bytes, raw: bytes, *, record_id: str = ID, channel: str = "terminal", stale: bool = False) -> dict:
    record = load(raw)
    other = {**record, "title": "wording edited after the approval was issued"} if stale else None
    return make_grant(key, record, kind="person_approval", record_id=record_id, field="readiness", role="person",
                      channel=channel, value="approved", content_of=other)


@pytest.mark.parametrize("name", NAMES)
def test_readiness_approved_without_evidence_is_refused_naming_field_value_and_person_approval(tmp_path, name):
    # covers: ACS-1800d-3
    # angle: discrimination
    """AC-1: approved with no evidence is refused_no_authority naming readiness, approved and the person's approval.

    Wrong versions caught: dropping the person_approval condition; dropping the value-approved
    condition (the reviewed control would then also be refused); a gate that always allows.
    """
    _path, _raw = one(tmp_path, ID, name)
    proc = run_cli(tmp_path, *set_args(ID, "readiness", "approved"))
    answer = answer_of(proc)
    assert answer["outcome"] == "refused_no_authority", answer
    assert refusal_names(answer, "readiness", "approved", "person"), answer
    assert proc.returncode == 2, proc.stderr
    # Paired control, same test: a non-approved value with no evidence must land (a gate that
    # refuses every readiness change, e.g. the approved-value condition dropped, fails here).
    control = answer_of(run_cli(tmp_path, *set_args(ID, "readiness", "reviewed")))
    assert control["outcome"] == "landed", control
    assert load(_path.read_bytes())["readiness"] == "reviewed"


@pytest.mark.parametrize("name", NAMES)
def test_approval_refusals_leave_the_file_byte_identical(tmp_path, name):
    # covers: ACS-1800d-3
    # angle: real_artifact
    """AC-1: bytes are equal before and after the no-evidence refusal."""
    path, raw = one(tmp_path, ID, name)
    answer = answer_of(run_cli(tmp_path, *set_args(ID, "readiness", "approved")))
    assert answer["outcome"] == "refused_no_authority", answer
    assert path.read_bytes() == raw


@pytest.mark.parametrize("name", NAMES)
def test_readiness_reviewed_needs_no_evidence_and_lands(tmp_path, name):
    # covers: ACS-1800d-3
    # angle: reachability
    """AC-2/3: reviewed lands with no evidence; on a fresh copy approved lands with a valid person grant."""
    (tmp_path / "reviewed").mkdir()
    path, _raw = one(tmp_path / "reviewed", ID, name)
    answer = answer_of(run_cli(tmp_path / "reviewed", *set_args(ID, "readiness", "reviewed")))
    assert answer["outcome"] == "landed", answer
    assert load(path.read_bytes())["readiness"] == "reviewed"

    (tmp_path / "approved").mkdir()
    path, raw = one(tmp_path / "approved", ID, name)
    key, specs = install_key(tmp_path / "approved")
    grant = _approval(key, raw)
    proc = seam_run(tmp_path / "approved", specs, *set_args(ID, "readiness", "approved", *evidence_args(grant)))
    answer = answer_of(proc)
    assert answer["outcome"] == "landed", answer
    assert load(path.read_bytes())["readiness"] == "approved"


@pytest.mark.parametrize("case", ["other_record", "stale_content", "graph_stage_channel"])
@pytest.mark.parametrize("name", NAMES)
def test_grant_naming_a_different_record_does_not_unlock_approval(tmp_path, name, case):
    # covers: ACS-1800d-3
    # angle: discrimination
    """AC-4: a validly signed grant that names another record (or is stale, or comes from graph_stage) is refused.

    Each grant is signed correctly with sign_grant, so a bad signature cannot be the reason.
    Wrong versions caught: dropping the record_id condition; dropping the content_sha256
    condition; accepting a graph_stage channel as a person.
    """
    path, raw = one(tmp_path, ID, name)
    bare = answer_of(run_cli(tmp_path, *set_args(ID, "readiness", "approved")))
    assert bare["outcome"] == "refused_no_authority", bare
    key, specs = install_key(tmp_path)
    grant = {
        "other_record": lambda: _approval(key, raw, record_id="ACS-200e"),
        "stale_content": lambda: _approval(key, raw, stale=True),
        "graph_stage_channel": lambda: _approval(key, raw, channel="graph_stage"),
    }[case]()
    proc = seam_run(tmp_path, specs, *set_args(ID, "readiness", "approved", *evidence_args(grant)))
    answer = answer_of(proc)
    assert answer["outcome"] == "refused_no_authority", answer
    assert path.read_bytes() == raw
