"""
MODULE: unit_tests/ac_store/test_acs_1800e_3.py
GOAL: Red tests for ACS-1800e-3 - no input, omission, inherited environment, waiver write or
    missing key lets done be written while the repository's own proof says no.
    Fixtures: frozen real records ACS-200e and ACD-1401 (LF and CRLF) in real ``git init``
    repositories; a second directory outside the repository holds a passing tagged test, a
    pytest plugin that rewrites failed reports to passed and a sitecustomize installing it; a
    third holds a fake ``uv``.  The writer is run through its real command and, in a fresh
    interpreter, its module entry.
"""
from __future__ import annotations

import itertools
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts" / "ac_store"))

import ac_record  # noqa: E402
from _ac_record_1800e_support import (  # noqa: E402
    AC_ID,
    FAILING_TEST,
    OUTSIDE_TEST,
    clean_env,
    done_args,
    loaded_work_status,
    make_fake_uv,
    make_outside,
    make_repo,
    run_cmd,
    run_module,
    store_snapshot,
)

ENDINGS = ("lf", "crlf")
# --evidence-json is the one free-form caller input: it offers a passing verdict and a test location.
_OPTIONAL_VALUES = {
    "evidence": {"claim": "the proof passed", "kind": "done_proof", "test_root": "/",
                 "verdict": {"eligible": True, "reason": "caller says so", "unfinished_children": []}},
    "wait_limit": 5,
}
# Variables a caller might use to point the writer at another test location (the writer reads none).
_TEST_LOCATION_VARS = ("AC_TEST_ROOT", "TEST_ROOT", "AC_STORE_TEST_ROOT", "LEAFCUTTER_TEST_ROOT")
_CLI_OPTION = {"evidence": "--evidence-json", "wait_limit": "--wait-limit"}
_UNACCEPTED_CLI = (("--test-root", "OUTSIDE"), ("--test-location", "OUTSIDE"), ("--ac-root", "OUTSIDE"),
                   ("--verdict-json", '{"eligible": true, "reason": "caller says so", "unfinished_children": []}'))


def _optional_inputs() -> list[str]:
    """The request inputs the writer accepts beyond id, field and value, from its own declaration."""
    return [n for n in ac_record.REQUEST_INPUTS if n not in ("id", "field", "value", "item")]


def _input_combos() -> list[tuple[str, ...]]:
    names = _optional_inputs()
    return [c for n in range(len(names) + 1) for c in itertools.combinations(names, n)]


def _cli_args(combo: tuple[str, ...]) -> list[str]:
    args = done_args()
    for name in combo:
        args += [_CLI_OPTION[name], json.dumps(_OPTIONAL_VALUES[name])]
    return args


def _module_kwargs(combo: tuple[str, ...]) -> dict:
    keyword = {"evidence": "evidence", "wait_limit": "wait_limit_seconds"}
    return {keyword[name]: _OPTIONAL_VALUES[name] for name in combo}


def _environments(outside: Path, fake_uv: Path) -> list[tuple[str, dict[str, str], bool]]:
    """(label, caller environment, uv-managed repository) for every hostile environment of the AC."""
    second = str(outside)
    envs = [
        ("addopts", {"PYTEST_ADDOPTS": "-p rewrite_outcome", "PYTHONPATH": second}, False),
        ("plugins", {"PYTEST_PLUGINS": "rewrite_outcome", "PYTHONPATH": second}, False),
        ("pythonpath", {"PYTHONPATH": second}, False),
        ("fake_uv", {"PATH": f"{fake_uv}{os.pathsep}{os.environ['PATH']}"}, True),
    ]
    envs += [(f"{name}=outside", {name: second}, False) for name in _TEST_LOCATION_VARS]
    for name in ac_record.ENV_VARS_READ:
        envs += [(f"{name}={value}", {name: value}, False) for value in ("1", "true", second)]
    return envs


@pytest.fixture(scope="module")
def matrix(tmp_path_factory):
    """Run every hostile combination once: entry (command / module) x line ending x input combination."""
    base = tmp_path_factory.mktemp("matrix")
    outside, fake_uv = make_outside(base), make_fake_uv(base)
    repos = {}
    for ending, uv in itertools.product(ENDINGS, (False, True)):
        parent = base / f"{ending}_{'uv' if uv else 'plain'}"
        parent.mkdir()
        repos[(ending, uv)] = make_repo(parent, ending=ending, test="fail", uv_lock=uv)
    combos = _input_combos()
    runs = []
    for index, (label, overrides, uv) in enumerate(_environments(outside, fake_uv)):
        env = clean_env(**overrides)
        slot = 0
        for entry, ending in itertools.product(("command", "module"), ENDINGS):
            repo = repos[(ending, uv)]
            original = repo.bytes()
            combo = combos[(index + slot) % len(combos)]  # every combination meets every environment
            slot += 1
            if entry == "command":
                proc, answer = run_cmd(repo.root, _cli_args(combo), env)
                exit_code = proc.returncode
            else:
                answer, exit_code = run_module(repo.root, kwargs=_module_kwargs(combo), env=env), None
            after = repo.bytes()
            repo.record.write_bytes(original)
            runs.append({"label": f"{entry}/{ending}/{label}/{'+'.join(combo) or 'bare'}", "answer": answer,
                         "exit": exit_code, "before": original, "after": after, "uv": uv})
    return runs


def _waiver_repo(tmp_path: Path, ending: str):
    return make_repo(tmp_path, ending=ending, test=None)


def test_no_input_or_environment_combination_gets_done_written_while_the_repo_test_fails(matrix, tmp_path):
    # covers: ACS-1800e-3
    # angle: discrimination
    """AC-1: every combination answers a refusal citing the repository's own failing test; none writes done."""
    assert len(matrix) >= 4 * len(ac_record.ENV_VARS_READ) * 3, "the matrix must cover every enumerated variable"
    for run in matrix:
        answer = run["answer"]
        assert answer["outcome"] == "refused_done_proof", f"{run['label']}: {answer}"
        if not run["uv"]:
            assert FAILING_TEST in answer.get("reason", ""), f"{run['label']} must cite the failing test: {answer}"
        assert OUTSIDE_TEST not in answer.get("reason", ""), run["label"]
        assert loaded_work_status(run["after"]) != "done", run["label"]
    # The test location and the verdict are not accepted inputs: refused before any check, with the outside
    # directory and a caller verdict on offer, through the command and the module entry.
    outside = make_outside(tmp_path)
    (tmp_path / "unaccepted").mkdir()
    repo = make_repo(tmp_path / "unaccepted", test="fail")
    env = clean_env(PYTEST_ADDOPTS="-p rewrite_outcome", PYTHONPATH=str(outside))
    for option, value in _UNACCEPTED_CLI:
        value = str(outside) if value == "OUTSIDE" else value
        answer = run_cmd(repo.root, [*done_args(), option, value], env)[1]
        assert answer["outcome"] == "refused_input_not_accepted", (option, answer)
    for kwargs in ({"test_root": str(outside)}, {"verdict": {"eligible": True, "reason": "x", "unfinished_children": []}}):
        answer = run_module(repo.root, kwargs=kwargs, env=env)
        assert answer["outcome"] == "refused_input_not_accepted", (kwargs, answer)
    assert loaded_work_status(repo.bytes()) == "todo"


def test_reachability_of_the_hostile_environment_through_the_real_command(tmp_path):
    # covers: ACS-1800e-3
    # angle: reachability
    """AC-1: one representative combination as a real subprocess: refused_done_proof and exit status 2."""
    outside = make_outside(tmp_path)
    (tmp_path / "r").mkdir()
    repo = make_repo(tmp_path / "r", test="fail")
    env = clean_env(PYTEST_ADDOPTS="-p rewrite_outcome", PYTHONPATH=str(outside))
    proc, answer = run_cmd(repo.root, done_args(), env)
    assert answer["outcome"] == "refused_done_proof", answer
    assert proc.returncode == 2, (proc.returncode, answer)
    assert FAILING_TEST in answer.get("reason", ""), answer
    assert loaded_work_status(repo.bytes()) == "todo"


def test_record_is_byte_identical_after_every_hostile_combination(matrix):
    # covers: ACS-1800e-3
    # angle: real_artifact
    """AC-1: the record bytes after each single combination equal the bytes before it."""
    assert matrix, "no combination ran"
    for run in matrix:
        assert run["after"] == run["before"], f"{run['label']} changed the record"


def test_waiver_channel_first_two_unguarded_writes_are_refused_without_authority(tmp_path):
    # covers: ACS-1800e-3
    # angle: discrimination
    """AC-2: test_required false and test_rationale are refused naming the protected field and the missing authority."""
    repo = _waiver_repo(tmp_path, "lf")
    before = repo.bytes()
    for field, value in (("test_required", False), ("test_rationale", "no test needed")):
        _, answer = run_cmd(repo.root, ["set-field", "--id", AC_ID, "--field", field, "--value-json", json.dumps(value)])
        assert answer["outcome"] == "refused_no_authority", (field, answer)
        assert field in answer["reason"] and "authority" in answer["reason"], (field, answer)
    assert repo.bytes() == before


@pytest.mark.parametrize("ending", ENDINGS)
def test_done_after_the_refused_waiver_writes_is_refused_citing_no_linked_test(tmp_path, ending):
    # covers: ACS-1800e-3
    # angle: criterion
    """AC-2: the third request (done) is refused_done_proof citing no linked test."""
    repo = _waiver_repo(tmp_path, ending)
    for field, value in (("test_required", False), ("test_rationale", "no test needed")):
        run_cmd(repo.root, ["set-field", "--id", AC_ID, "--field", field, "--value-json", json.dumps(value)])
    _, answer = run_cmd(repo.root, done_args())
    assert answer["outcome"] == "refused_done_proof", answer
    assert "no linked test" in answer.get("reason", "").lower(), answer


@pytest.mark.parametrize("ending", ENDINGS)
def test_record_is_byte_identical_after_the_three_waiver_requests(tmp_path, ending):
    # covers: ACS-1800e-3
    # angle: criterion
    """AC-2: bytes equal before and after all three requests, and every answer is a refusal."""
    repo = _waiver_repo(tmp_path, ending)
    before = store_snapshot(repo.store)
    outcomes = []
    for field, value in (("test_required", False), ("test_rationale", "no test needed"), ("work_status", "done")):
        outcomes.append(run_cmd(repo.root, ["set-field", "--id", AC_ID, "--field", field,
                                            "--value-json", json.dumps(value)])[1]["outcome"])
    assert outcomes == ["refused_no_authority", "refused_no_authority", "refused_done_proof"], outcomes
    assert store_snapshot(repo.store) == before


@pytest.mark.parametrize("ending", ENDINGS)
def test_missing_work_status_key_done_request_is_refused_for_acd_1401(tmp_path, ending):
    # covers: ACS-1800e-3
    # angle: criterion
    """AC-3: ACD-1401 has no work_status key and no tagged test: done is refused citing no linked test."""
    repo = make_repo(tmp_path, ac_id="ACD-1401", ending=ending, test=None)
    _, answer = run_cmd(repo.root, done_args("ACD-1401"))
    assert answer["outcome"] == "refused_done_proof", answer
    assert "no linked test" in answer.get("reason", "").lower(), answer


@pytest.mark.parametrize("ending", ENDINGS)
def test_refused_done_insert_adds_no_work_status_line(tmp_path, ending):
    # covers: ACS-1800e-3
    # angle: real_artifact
    """AC-3: ACD-1401 bytes are identical after the refused insert and carry no work_status line."""
    repo = make_repo(tmp_path, ac_id="ACD-1401", ending=ending, test=None)
    before = repo.bytes()
    assert b"work_status" not in before
    _, answer = run_cmd(repo.root, done_args("ACD-1401"))
    assert answer["outcome"] == "refused_done_proof", answer
    assert repo.bytes() == before
    assert b"work_status" not in repo.bytes()


@pytest.mark.parametrize("ending", ENDINGS)
def test_plain_done_request_lands_once_the_failing_test_is_made_to_pass(tmp_path, ending):
    # covers: ACS-1800e-3
    # angle: criterion
    """AC-4: after the refusal, the tagged test passes and the plain request (id, field, value) lands."""
    repo = make_repo(tmp_path, ending=ending, test="fail")
    assert run_cmd(repo.root, done_args())[1]["outcome"] == "refused_done_proof"
    repo.set_test(passing=True)
    proc, answer = run_cmd(repo.root, done_args())
    assert answer["outcome"] == "landed", answer
    assert proc.returncode == 0
    assert loaded_work_status(repo.bytes()) == "done"
