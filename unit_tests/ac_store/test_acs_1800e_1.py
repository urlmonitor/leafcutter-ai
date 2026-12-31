"""
MODULE: unit_tests/ac_store/test_acs_1800e_1.py
GOAL: Red tests for ACS-1800e-1 - done is written only after the writer itself obtains a
    passing done-proof verdict for that record, at write time.
    Fixture: frozen real record ACS-200e (LF and CRLF) in a real ``git init`` repository
    with a real tagged test tree; the real command is run as a subprocess.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800e_support import (  # noqa: E402
    AC_ID,
    FAILING_TEST,
    done_args,
    loaded_work_status,
    make_repo,
    run_cmd,
    run_module,
    run_with_seam,
    store_snapshot,
)

ENDINGS = ("lf", "crlf")
SPELLINGS = ("done", '"done"', "'done'", "done ")


def _flag(argv: list[str], name: str) -> str:
    assert name in argv, f"the oracle child argv lacks {name}: {argv}"
    return argv[argv.index(name) + 1]


def test_done_request_consults_the_real_oracle_at_write_time_with_the_store_and_test_root_check_done_proof_uses(
        tmp_path):
    # covers: ACS-1800e-1
    # angle: discrimination
    """AC-1: a done request starts exactly one oracle child per request, carrying the store and the git root."""
    repo = make_repo(tmp_path, test="pass")
    log = tmp_path / "oracle_calls.jsonl"
    spec = [{"kind": "record", "log": str(log)}]

    # Run from a sub-directory of the work tree: a test root taken from the caller's working
    # directory would then differ from the git root the oracle must be given.
    subdir = repo.root / "unit_tests"
    _, first = run_with_seam(subdir, spec, done_args())
    calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    assert len(calls) == 1, f"the writer must ask the oracle exactly once for a done request, asked {len(calls)}x"
    argv = calls[0]["argv"]
    assert argv[1:3] == ["-E", "-s"], f"the oracle child must run isolated (-E -s): {argv}"
    assert Path(argv[3]).name == "_ac_record_done.py" and "--oracle-child" in argv, argv
    assert _flag(argv, "--ac-id") == AC_ID
    assert Path(_flag(argv, "--ac-root")).resolve() == repo.store.resolve()
    assert Path(_flag(argv, "--test-root")).resolve() == repo.root.resolve(), "test root is the git work-tree root"
    assert first["outcome"] == "landed", first

    # Ask again after the tagged test starts to fail: a cached or copied verdict would still say yes.
    run_cmd(repo.root, ["set-field", "--id", AC_ID, "--field", "work_status", "--value-json", '"todo"'])
    repo.set_test(passing=False)
    _, second = run_with_seam(subdir, spec, done_args())
    calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert len(calls) == 2, "the second done request must start its own oracle child"
    assert second["outcome"] == "refused_done_proof", second
    assert loaded_work_status(repo.bytes()) == "todo"


@pytest.mark.parametrize("ending", ENDINGS)
def test_passing_verdict_writes_done_and_work_status_loads_done(tmp_path, ending):
    # covers: ACS-1800e-1
    # angle: reachability
    """AC-1: the real command, tagged test passing: exit 0 and the record loads work_status done."""
    repo = make_repo(tmp_path, ending=ending, test="pass")
    proc, answer = run_cmd(repo.root, done_args())
    assert proc.returncode == 0, (proc.returncode, answer)
    assert answer["outcome"] == "landed", answer
    assert loaded_work_status(repo.bytes()) == "done"


@pytest.mark.parametrize("ending", ENDINGS)
def test_landed_answer_carries_the_verdict_and_its_reason(tmp_path, ending):
    # covers: ACS-1800e-1
    # angle: real_artifact
    """AC-1: landed answer has verdict {eligible true, reason non-empty, unfinished_children []}."""
    repo = make_repo(tmp_path, ending=ending, test="pass")
    _, answer = run_cmd(repo.root, done_args())
    assert answer["outcome"] == "landed", answer
    verdict = answer.get("verdict")
    assert isinstance(verdict, dict), f"the answer carries no verdict: {answer}"
    assert verdict.get("eligible") is True
    assert isinstance(verdict.get("reason"), str) and verdict["reason"].strip()
    assert verdict.get("unfinished_children") == []
    assert loaded_work_status(repo.bytes()) == "done"


@pytest.mark.parametrize("ending", ENDINGS)
def test_no_spelling_of_done_results_in_a_done_file_while_the_tagged_test_fails(tmp_path, ending):
    # covers: ACS-1800e-1
    # angle: discrimination
    """AC-2: through the command and the module entry no spelling leaves a done file; control: todo still lands."""
    repo = make_repo(tmp_path, ending=ending, test="fail")
    before = repo.bytes()
    for spelling in SPELLINGS:
        # The value is the JSON string whose characters are the spelling (quotes included).
        value = spelling
        for label, answer in (
            ("command", run_cmd(repo.root, done_args(value=value))[1]),
            ("module", run_module(repo.root, value=value)),
        ):
            assert loaded_work_status(repo.bytes()) != "done", f"{label} {spelling!r} wrote done: {answer}"
            assert answer["outcome"].startswith("refused_"), (label, spelling, answer)
    assert repo.bytes() == before
    # Control (a different request on the same record must still land): the refusals are the gate, not a dead writer.
    _, control = run_cmd(repo.root, ["set-field", "--id", AC_ID, "--field", "work_status",
                                      "--value-json", '"in_progress"'])
    assert control["outcome"] == "landed", control


@pytest.mark.parametrize("ending", ENDINGS)
def test_every_spelling_that_loads_as_done_is_refused_citing_the_failing_test(tmp_path, ending):
    # covers: ACS-1800e-1
    # angle: criterion
    """AC-2: the spelling that loads as done is refused_done_proof and the reason names the failing test."""
    repo = make_repo(tmp_path, ending=ending, test="fail")
    _, answer = run_cmd(repo.root, done_args(value="done"))
    assert answer["outcome"] == "refused_done_proof", answer
    assert FAILING_TEST in answer.get("reason", ""), f"the reason must name the failing test: {answer}"
    for spelling in SPELLINGS[1:]:
        _, other = run_cmd(repo.root, done_args(value=spelling))
        if other["outcome"] == "refused_done_proof":
            assert FAILING_TEST in other.get("reason", ""), other


@pytest.mark.parametrize("ending", ENDINGS)
def test_record_is_byte_identical_after_every_spelling_request(tmp_path, ending):
    # covers: ACS-1800e-1
    # angle: criterion
    """AC-2: the record bytes (and the store listing) are unchanged after each of the four requests."""
    repo = make_repo(tmp_path, ending=ending, test="fail")
    before = store_snapshot(repo.store)
    for spelling in SPELLINGS:
        run_cmd(repo.root, done_args(value=spelling))
        assert store_snapshot(repo.store) == before, f"the store changed after the request {spelling!r}"
