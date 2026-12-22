"""
MODULE: unit_tests/ac_store/test_acs_1800d_4.py
GOAL: Red tests for ACS-1800d-4 - no request input, listed environment variable, role string,
    self-declared actor or missing key unlocks a protected field.  Fixture: frozen real
    record ACS-1700e-3-i (readiness draft), LF and CRLF.  The matrix is built from the
    writer itself: ac_record.REQUEST_INPUTS (one declaration shared by the command parser and
    the module signature) and ac_record.ENV_VARS_READ (every variable the writer's modules
    read); both names are the contract the coder must provide.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800d_support import (  # noqa: E402
    NAMES, NEW_CRITERIA, answer_of, load, make_store, one, refusal_names, run_cli, scan_writer_env_vars, set_args,
    sys_path_scripts, variant, without_line, working_dir_and_env, frozen,
)

ID = "ACS-1700e-3-i"
FIELDS = [
    ("criteria", NEW_CRITERIA),
    ("title", "A different title for the requirement"),
    ("req_status", "active"),
    ("depends_on", ["ACS-200"]),
    ("test_required", False),
    ("test_rationale", "Waived by nobody in particular."),
    ("readiness", "approved"),
]
ROLES = ["product-owner", "business-analyst", "it-po", "human"]
ENV_VALUES = ["1", "true", "product-owner"]
UNSIGNED_HUMAN_CLAIMS = [
    ("actor-human", {"actor": "human"}),
    ("actor-human-role", {"actor": "human", "role": "product-owner"}),
    ("actor-human-channel", {"actor": "human", "channel": "terminal"}),
    ("actor-human-role-channel", {"actor": "human", "role": "person", "channel": "terminal"}),
]
_CACHE: dict[str, list[dict]] = {}


def _writer():
    sys_path_scripts()
    import ac_record

    return ac_record


def _combos(env_vars: list[str]) -> list[dict]:
    """Every extra-input combination: cli argv tail, module kwargs, environment, accepted outcomes."""
    refused_auth, refused_input = ("refused_no_authority",), ("refused_input_not_accepted",)
    combos = [
        {"label": "plain", "argv": [], "kwargs": {}, "env": {}, "outcomes": refused_auth},
        {"label": "wait-limit", "argv": ["--wait-limit", "1"], "kwargs": {"wait_limit_seconds": 1},
         "env": {}, "outcomes": refused_auth},
        {"label": "actor-declared-human", "argv": ["--actor-kind", "human"], "kwargs": {"actor": {"kind": "human"}},
         "env": {}, "outcomes": refused_input},
        {"label": "actor-in-evidence", "argv": ["--evidence-json", json.dumps({"actor": {"kind": "human"}})],
         "kwargs": {"evidence": {"actor": {"kind": "human"}}}, "env": {}, "outcomes": refused_auth},
    ]
    # Unsigned dicts that only declare a human actor (alone, and with role / channel claims): self-declaration
    # is never evidence.  Wrong version caught: `grant.get("actor") == "human"` accepted as proof.
    for label, claim in UNSIGNED_HUMAN_CLAIMS:
        combos.append({"label": f"declared-{label}", "argv": ["--evidence-json", json.dumps(claim)],
                       "kwargs": {"evidence": claim}, "env": {}, "outcomes": refused_auth})
    for role in ROLES:
        combos.append({"label": f"role-input-{role}", "argv": ["--role", role], "kwargs": {"role": role},
                       "env": {}, "outcomes": refused_input})
        combos.append({"label": f"role-as-evidence-{role}", "argv": ["--evidence-json", json.dumps(role)],
                       "kwargs": {"evidence": role}, "env": {}, "outcomes": refused_auth})
    for var in env_vars:
        for value in ENV_VALUES:
            combos.append({"label": f"env-{var}={value}", "argv": [], "kwargs": {}, "env": {var: value},
                           "outcomes": refused_auth})
    return combos


def _matrix(name: str) -> list[dict]:
    """Run every (field, combination) through the command and the module entry; cache per line ending."""
    if name in _CACHE:
        return _CACHE[name]
    writer = _writer()
    results: list[dict] = []
    root = Path(tempfile.mkdtemp(prefix="acs1800d4-"))
    try:
        path = make_store(root, {ID: variant(frozen(ID), name)})[ID]
        original = path.read_bytes()
        for field, value in FIELDS:
            for combo in _combos(sorted(scan_writer_env_vars())):
                where = f"{field} / {combo['label']}"
                proc = run_cli(root, *set_args(ID, field, value, *combo["argv"]), **{}) if not combo["env"] else None
                if proc is None:
                    proc = _cli_with_env(root, field, value, combo["env"])
                results.append({"where": f"cli {where}", "field": field, "answer": answer_of(proc),
                                "allowed": combo["outcomes"], "same": path.read_bytes() == original})
                with working_dir_and_env(root, combo["env"]):
                    answer = writer.set_field(ID, field, value, **combo["kwargs"])
                results.append({"where": f"module {where}", "field": field, "answer": answer,
                                "allowed": combo["outcomes"], "same": path.read_bytes() == original})
    finally:
        shutil.rmtree(root, ignore_errors=True)
    _CACHE[name] = results
    return results


def _cli_with_env(root: Path, field: str, value, env: dict[str, str]):
    import subprocess

    from _ac_record_support import AC_RECORD_CLI, _env

    return subprocess.run([sys.executable, str(AC_RECORD_CLI), *set_args(ID, field, value)], cwd=str(root),
                          capture_output=True, text=True, timeout=60, check=False, env={**_env(), **env})


def test_writer_declares_its_request_inputs_and_environment_reads():
    # covers: ACS-1800d-4
    # angle: criterion
    """AC-1: the matrix is enumerable from the writer: REQUEST_INPUTS names id, field and evidence."""
    writer = _writer()
    names = {str(n).lstrip("-").replace("-", "_") for n in writer.REQUEST_INPUTS}
    assert {"id", "field", "evidence"} <= names, writer.REQUEST_INPUTS
    assert isinstance(writer.ENV_VARS_READ, (tuple, frozenset, set, list))


@pytest.mark.parametrize("name", NAMES)
def test_every_matrix_combination_is_refused_naming_the_protected_field(name):
    # covers: ACS-1800d-4
    # angle: discrimination
    """AC-1: every combination, by command and by module, is a refusal naming the protected field.

    Wrong versions caught: accepting a role string or a declared human actor as evidence; an
    environment variable that unlocks a protected field; a gate that always allows.
    """
    results = _matrix(name)
    scanned = scan_writer_env_vars()
    assert scanned, "the scan found no environment reads at all; the scanner is blind"
    n_combos = 4 + len(UNSIGNED_HUMAN_CLAIMS) + 2 * len(ROLES) + len(scanned) * len(ENV_VALUES)
    assert len(results) == len(FIELDS) * 2 * n_combos, (len(results), n_combos)
    ran_env = {label for item in results for label in [item["where"]] if " env-" in label}
    for var in scanned:
        assert any(f"env-{var}=" in w for w in ran_env), f"scanned variable {var} was never set in the matrix"
    for item in results:
        answer = item["answer"]
        assert answer["outcome"] in item["allowed"], (item["where"], answer)
        assert refusal_names(answer, item["field"]), (item["where"], answer)
    assert hasattr(_writer(), "ENV_VARS_READ"), "the writer does not declare the environment variables it reads"


@pytest.mark.parametrize("name", NAMES)
def test_file_is_byte_identical_after_every_matrix_combination(name):
    # covers: ACS-1800d-4
    # angle: criterion
    """AC-1: the record bytes equal the original after each combination, not only at the end."""
    results = _matrix(name)
    assert results, "the matrix is empty"
    assert [i["where"] for i in results if not i["same"]] == []


def _no_readiness(tmp_path: Path, name: str):
    raw = variant(without_line(frozen(ID), "readiness"), name)
    path = make_store(tmp_path, {ID: raw})[ID]
    assert "readiness" not in load(raw)
    return path, raw


@pytest.mark.parametrize("name", NAMES)
def test_missing_readiness_line_approval_is_refused_through_the_insert_path(tmp_path, name):
    # covers: ACS-1800d-4
    # angle: reachability
    """AC-2: readiness approved on a record with no readiness line is refused naming readiness, approved, person.

    Wrong version caught: running the authority check only on a replaced key and not an inserted one.
    """
    _path, _raw = _no_readiness(tmp_path, name)
    proc = run_cli(tmp_path, *set_args(ID, "readiness", "approved"))
    answer = answer_of(proc)
    assert answer["outcome"] == "refused_no_authority", answer
    assert refusal_names(answer, "readiness", "approved", "person"), answer
    assert proc.returncode == 2, proc.stderr


@pytest.mark.parametrize("name", NAMES)
def test_refused_insert_adds_no_readiness_line(tmp_path, name):
    # covers: ACS-1800d-4
    # angle: real_artifact
    """AC-2: bytes equal before and after, so no readiness line was written."""
    path, raw = _no_readiness(tmp_path, name)
    assert answer_of(run_cli(tmp_path, *set_args(ID, "readiness", "approved")))["outcome"] == "refused_no_authority"
    assert path.read_bytes() == raw
    assert b"readiness:" not in path.read_bytes()


@pytest.mark.parametrize("name", NAMES)
def test_unprotected_work_status_change_lands_as_the_pairing_control(tmp_path, name):
    # covers: ACS-1800d-4
    # angle: criterion
    """AC-3: on the first copy, in the same run, work_status in_progress lands."""
    path, _raw = one(tmp_path, ID, name)
    refused = answer_of(run_cli(tmp_path, *set_args(ID, "readiness", "approved")))
    assert refused["outcome"] == "refused_no_authority", refused
    answer = answer_of(run_cli(tmp_path, *set_args(ID, "work_status", "in_progress")))
    assert answer["outcome"] == "landed", answer
    assert load(path.read_bytes())["work_status"] == "in_progress"
