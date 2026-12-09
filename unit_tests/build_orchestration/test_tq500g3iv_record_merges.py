"""
MODULE: unit_tests/build_orchestration/test_tq500g3iv_record_merges.py
GOAL: ``consumer_sweep.py record`` adds to the list already stored for its work
    key instead of replacing it: a re-dispatched test writer that records only its
    new edits keeps the earlier entries, and the same file + test recorded again
    keeps only the latest entry.

AC: docs/acceptance-criteria/testing-quality/TQ-500-checks-that-can-fail/TQ-500g-3-iv.yaml

REAL ARTIFACTS: scratch git repos and the real record / check CLIs (shared
TQ-500g-3-i fixtures).

BEFORE THE FIX: the second record replaced the stored list, so the edit named
only in the first record was reported ``unlisted`` and the work stopped.
"""

from __future__ import annotations

import json
from pathlib import Path

import unit_tests.build_orchestration._tq500g3i_fixtures as fx


def _stored(repo: fx.Repo, key: str) -> list[dict]:
    path = repo.git_dir() / "leafcutter" / "work" / key / "consumer_sweep.json"
    return json.loads(path.read_bytes().decode("utf-8"))["entries"]


def test_second_record_under_the_same_key_keeps_the_first_entries(tmp_path: Path):
    # covers: TQ-500g-3-iv
    # angle: criterion
    # must_catch: record writes only the new entries, wiping the list an earlier dispatch stored for the key
    repo = fx.build(tmp_path, edits=("refresh", "retry"), add_new_file=False)
    fx.recorded(repo, [fx.entry(fx.REFRESH, "test_refresh_on")], fx.W1_KEY)
    proc, out = fx.record(repo, [fx.entry(fx.RETRY, "test_retry_limit")], fx.W1_KEY)
    assert proc.returncode == 0 and out["recorded"] is True and out["entries"] == 2, out
    assert fx.pairs(_stored(repo, fx.W1_KEY)) == {(fx.REFRESH, "test_refresh_on"), (fx.RETRY, "test_retry_limit")}
    proc, checked = fx.check(repo)
    fx.assert_check_shape(proc, checked)
    assert checked["passed"] is True and checked["unlisted"] == [], checked


def test_same_file_and_test_recorded_again_keeps_only_the_latest(tmp_path: Path):
    # covers: TQ-500g-3-iv
    # angle: boundary
    # must_catch: merge appends blindly, so a re-recorded test is listed twice with its stale note
    repo = fx.build(tmp_path, edits=("refresh",), add_new_file=False)
    fx.recorded(repo, [fx.entry(fx.REFRESH, "test_refresh_on", note="first note")], fx.W1_KEY)
    fx.recorded(repo, [fx.entry(fx.REFRESH, "test_refresh_on", note="second note")], fx.W1_KEY)
    stored = _stored(repo, fx.W1_KEY)
    assert [(e["test"], e["note"]) for e in stored] == [("test_refresh_on", "second note")], stored


def test_other_work_keys_are_never_merged(tmp_path: Path):
    # covers: TQ-500g-3-iv
    # angle: boundary
    # must_catch: merge reads every list in the worktree instead of the one stored for this work key
    repo = fx.build(tmp_path, edits=("refresh", "retry"), add_new_file=False)
    fx.recorded(repo, [fx.entry(fx.REFRESH, "test_refresh_on")], fx.W1_KEY)
    fx.recorded(repo, [fx.entry(fx.RETRY, "test_retry_limit")], fx.W2_KEY)
    assert fx.pairs(_stored(repo, fx.W2_KEY)) == {(fx.RETRY, "test_retry_limit")}
