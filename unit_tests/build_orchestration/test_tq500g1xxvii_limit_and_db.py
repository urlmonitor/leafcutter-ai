"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxvii_limit_and_db.py
GOAL: The size limit on the ignored files that are copied (2 GB unless the user sets another,
    a value that is not a whole number refused by name), and the database put-back of a wrong
    version whose SQL is read from the copy.

AC: docs/acceptance-criteria/testing-quality/TQ-500-checks-that-can-fail/TQ-500g-1-xxvii.yaml

REAL ARTIFACTS: the sandboxes of _tq500g1xxvii_fixtures and _tq500g2i_fixtures, the real runner
CLI. The default limit is checked without 2 GB of disk: the runner process is told that one
small ignored file has the size.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1_fixtures as g1
import unit_tests.build_orchestration._tq500g1xxvii_fixtures as fx
import unit_tests.build_orchestration._tq500g2i_fixtures as db

_GB = 1024 * 1024 * 1024
_MB = 1024 * 1024


def _assert_refused_without_a_copy(box: fx.Box, verdict: dict, before: dict) -> None:
    assert verdict["gate_passed"] is False, f"the copy limit was not applied: {verdict}"
    assert not fx.judged(verdict), verdict["results"]
    assert not [r for r in box.log() if r["altered"]], box.log()
    assert not box.outside_runs(), "a copy was made and a test ran in it"
    assert box.workspace() == before


def test_ignored_files_over_the_set_limit_stop_the_copy_and_name_the_largest_folder(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = fx.build_box(tmp_path, ignored={"a_small/blob.bin": b"a" * (100 * 1024), "z_big/blob.bin": b"z" * (3 * _MB)})
    before = box.workspace()
    _proc, verdict = fx.run(box, **{fx.LIMIT_ENV: "1"})
    _assert_refused_without_a_copy(box, verdict, before)
    reason = str(verdict["reason"])
    assert "z_big" in reason and "a_small" not in reason, reason
    assert "3145728" in reason or "3.0 M" in reason or "3 M" in reason, reason
    box.clear_log()
    _proc, verdict = fx.run(box, **{fx.LIMIT_ENV: "100"})
    assert verdict["gate_passed"] is True, verdict
    assert box.log() and box.outside_runs() == box.log(), "T1 did not run outside the workspace"


def test_default_limit_of_2_gb_applies_when_the_variable_is_unset(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = fx.build_box(tmp_path, ignored={"big_ignored/huge.bin": b"x"})
    before = box.workspace()
    _proc, verdict = fx.run(box, TQ_XXVII_FAKE_SIZE=str(2 * _GB + _MB))
    _assert_refused_without_a_copy(box, verdict, before)
    assert "big_ignored" in str(verdict["reason"]), verdict["reason"]
    box.clear_log()
    _proc, verdict = fx.run(box, TQ_XXVII_FAKE_SIZE=str(2 * _GB - _MB))
    assert verdict["gate_passed"] is True, f"just under 2 GB must be copied: {verdict}"
    assert box.log() and box.outside_runs() == box.log(), "T1 did not run outside the workspace"


@pytest.mark.parametrize("value", ["abc", "1.5", "2GB"])
def test_limit_that_is_not_a_whole_number_is_refused_by_name(tmp_path: Path, value: str):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    box = fx.build_box(tmp_path)
    before = box.workspace()
    _proc, verdict = fx.run(box, **{fx.LIMIT_ENV: value})
    _assert_refused_without_a_copy(box, verdict, before)
    assert fx.LIMIT_ENV in str(verdict["reason"]), verdict["reason"]


def test_database_wrong_version_from_the_copy_is_put_back_and_checked(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    with db.Listener() as listener:
        proj = db.build_project(tmp_path, address=db.address_for(listener.port), source="altered")
        suite = proj.work / db.TEST_FILE
        text = suite.read_text(encoding="utf-8")
        from_env = 'Path(os.environ["TQ_G2I_SOURCE"])'
        call = '    _ev(ev="call", conn=installed_from_source.tq_id)\n'
        assert from_env in text and call in text, "the database suite no longer has the lines this test rewrites"
        from_file = 'Path(__file__).resolve().parents[1].joinpath("db", "fn_refresh_due.sql")'
        seen = ('    _ev(ev="seen", root=str(Path(__file__).resolve().parents[1]),\n'
                '        catalogue=Path(os.environ["TQ_G2I_CATALOG"]).read_text(encoding="utf-8"))\n')
        suite.write_bytes(text.replace(from_env, from_file).replace(call, call + seen).encode("utf-8"))
        gitfx.commit_all(proj.work, "the suite installs the SQL from its own place")
        before = db.source_bytes(proj)
        _proc, verdict = db.run_runner(proj)
    assert verdict["gate_passed"] is True, verdict
    assert [r["result"] for r in db.rows(verdict, db.WV_DROP)] == ["caught"], verdict
    under_wrong = [e for e in db.events(proj) if e["ev"] == "seen" and "retry_due condition is gone" in e["catalogue"]]
    assert under_wrong, "no test saw the wrong version in the database"
    assert not [e["root"] for e in under_wrong if fx.inside(e["root"], proj.work)], "the wrong version was read in the workspace"
    assert db.normal(db.catalogue_text(proj)) == db.normal(db.AS_WRITTEN), db.catalogue_text(proj)
    assert db.source_bytes(proj) == before
    assert g1.git_state(proj.work)["stash"] == ""
