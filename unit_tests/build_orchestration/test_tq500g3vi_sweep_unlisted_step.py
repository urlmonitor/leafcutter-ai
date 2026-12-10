"""
MODULE: unit_tests/build_orchestration/test_tq500g3vi_sweep_unlisted_step.py
GOAL: ``consumer_sweep.py unlisted`` reports exactly the existing-test edits no sweep list names -- the edits that
    would stop ``check`` for any later ticket in the same worktree -- without running a test (TQ-500g-3-vi).
BUSINESS CONTEXT: build-feature.js asks this after a ticket halted in a shared epic worktree, to decide whether
    the halted ticket's leftovers would stop every later ticket's before-commit sweep check. A real scratch git
    repo; the real CLI.
"""

from __future__ import annotations

import sys
from pathlib import Path

_UNIT_TESTS_DIR = Path(__file__).resolve().parent.parent
if str(_UNIT_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_UNIT_TESTS_DIR))

import unit_tests.build_orchestration._tq500g3i_fixtures as fx  # noqa: E402


def _unlisted(repo):
    cmd = [sys.executable, str(fx.SWEEP), "unlisted", "--test-root", str(repo.root), "--base-ref", "HEAD"]
    return fx._run(cmd, repo, "", "unlisted")  # noqa: SLF001 -- the fixtures' one runner


def test_unlisted_step_names_the_edits_a_later_check_would_stop_on(tmp_path: Path):
    # covers: TQ-500g-3-vi
    # angle: criterion
    # must_catch: an edit already named in a recorded list reported as a leftover that blocks later tickets
    # must_catch: an unlisted edit to an existing test or conftest fixture left out of the answer
    repo = fx.build(tmp_path)
    fx.recorded(repo, fx.W1_LIST)  # refresh and retry are listed; the export edits and the fixture are not
    proc, out = _unlisted(repo)
    assert proc.returncode == 0 and out["readable"] is True and out["error"] is None, (proc.returncode, out, proc.stderr[-300:])
    assert fx.pairs(out["unlisted"]) == {(fx.EXPORT, "test_export_csv"), (fx.EXPORT, "test_export_json"), (fx.CONFTEST, fx.FIXTURE)}, out
    assert out["files"] == sorted({fx.EXPORT, fx.CONFTEST}), out
    assert fx.GATE_FILE not in out["files"], "a new test file is not an edit to an existing test"
    # agreement with check: once the rest is recorded, neither reports an unlisted edit
    fx.recorded(repo, fx.W2_LIST, fx.W2_KEY)
    proc, out = _unlisted(repo)
    assert out["unlisted"] == [] and out["files"] == [], out
    _proc, checked = fx.check(repo)
    assert checked["unlisted"] == [], checked


def test_unlisted_step_outside_a_repository_is_unreadable(tmp_path: Path):
    # covers: TQ-500g-3-vi
    # angle: failure
    # must_catch: an unreadable worktree answered as "no unlisted edits"
    outside = tmp_path / "not_a_repo"
    outside.mkdir()
    repo = fx.Repo(outside, tmp_path / "ac")
    proc, out = _unlisted(repo)
    assert proc.returncode == 1 and out["readable"] is False and out["error"], (proc.returncode, out)
