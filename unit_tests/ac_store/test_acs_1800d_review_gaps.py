"""
MODULE: unit_tests/ac_store/test_acs_1800d_review_gaps.py
GOAL: Pin three gaps a reviewer found in the ACS-1800d writer: a malformed grant proof must
    refuse (not crash), an empty protected list must fail closed, and ENV_VARS_READ must equal
    the environment variables the writer's source actually reads.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800d_support import (  # noqa: E402
    NAMES, answer_of, evidence_args, install_copy, install_key, load, make_grant, one,
    run_cli, scan_writer_env_vars, seam_run, set_args, sys_path_scripts,
)


@pytest.mark.parametrize("proof", ["café", 12345, None, ["x"]], ids=["non_ascii", "int", "null", "list"])
@pytest.mark.parametrize("name", NAMES)
def test_grant_with_non_ascii_or_non_string_proof_is_refused_and_record_unchanged(tmp_path, name, proof):
    # covers: ACS-1800d-2
    # angle: failure
    """AC-1: a grant whose proof is non-ASCII or not a string answers refused_no_authority (exit 2), no crash.

    Wrong version caught: hmac.compare_digest called on a str with non-ASCII text (TypeError, crash).
    The key is reached through the seam so the proof comparison is actually executed.
    """
    path, raw = one(tmp_path, "ACS-200e", name)
    key, specs = install_key(tmp_path)
    grant = make_grant(key, load(raw), kind="requirement_defining", record_id="ACS-200e", field="title",
                       role="product-owner", channel="graph_stage")
    grant["proof"] = proof
    proc = seam_run(tmp_path, specs, *set_args("ACS-200e", "title", "A title nobody granted", *evidence_args(grant)))
    answer = answer_of(proc)
    assert answer["outcome"] == "refused_no_authority", (answer, proc.stderr)
    assert proc.returncode == 2, proc.stderr
    assert path.read_bytes() == raw


def _empty_list(list_path: Path) -> None:
    data = json.loads(list_path.read_text(encoding="utf-8"))
    data["protected"] = []
    list_path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("name", NAMES)
def test_empty_protected_array_fails_closed(tmp_path, name):
    # covers: ACS-1800d-1
    # angle: discrimination
    """AC-1: a schema-valid list with an empty protected array answers internal_error naming the list.

    Wrong version caught: treating an empty list as "nothing is protected", so a title change lands
    with no evidence.  Same outcome as the missing/malformed cases.
    """
    root = tmp_path / "root"
    root.mkdir()
    path, raw = one(root, "ACS-200e", name)
    cli = install_copy(tmp_path / "install", mutate=_empty_list)
    proc = run_cli(root, *set_args("ACS-200e", "title", "A title with no evidence"), cli=cli)
    answer = answer_of(proc)
    assert answer["outcome"] == "internal_error", answer
    assert "ac_record_protected_fields" in json.dumps(answer).lower(), answer
    assert path.read_bytes() == raw


def test_env_vars_read_equals_the_variables_the_writer_source_reads():
    # covers: ACS-1800d-4
    # angle: discrimination
    """AC-1: ENV_VARS_READ is enumerated from the writer's source, not hand-listed.

    Wrong versions caught: a variable read in any of the four modules but missing from the
    declaration, or a declared name no module reads.
    """
    sys_path_scripts()
    import ac_record

    scanned = scan_writer_env_vars()
    assert scanned, "the scan found no environment reads at all; the scanner is blind"
    assert scanned == set(ac_record.ENV_VARS_READ), (sorted(scanned), sorted(ac_record.ENV_VARS_READ))
