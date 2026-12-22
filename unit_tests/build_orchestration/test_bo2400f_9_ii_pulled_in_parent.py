"""
MODULE: unit_tests/build_orchestration/test_bo2400f_9_ii_pulled_in_parent.py
GOAL: BO-2400f-9-ii proof tests -- the fast lane's finish-time done transition
      and the commit-time done-proof check apply ONE composite rule.
BUSINESS CONTEXT: A fast-lane run for BO-4500c-2 pulled in the L2 composite
      BO-4500c-1 through depends_on while its four children were still todo.
      mark_done flipped the parent done, the check-done-proof hook refused the
      commit, and had the parent stayed todo the stale-todo guard would have
      failed the run instead -- so the run could not ship either way. The rule
      the user approved: such a parent stays todo and does not fail the run; a
      parent whose children are all done (including ones flipped in the same
      finish step) is still marked done.
ARCHITECTURE: Module-level test functions that drive the real CLI entry point
      ``fast_lane.main(["mark_done", ...])`` in-process (argument parsing
      included), following test_bo2400f_7_cli_proof.py: BO-2900's
      reachability guard only observes a proof that enters ``main`` in the
      test's own process, so a subprocess-only test cannot carry the covers
      tag. Each test builds its own temp AC store (under a directory named
      ``acceptance-criteria`` so the hook resolves children exactly as it does
      in the repo) and a temp test tree of passing covers-tagged tests that
      mark_done's coverage gate really runs. The hook's own
      ``check_staged_done_proofs`` is then run over every record to prove the
      two readers agree.

=== Fixture-authenticity mandate ===

AC YAML fixtures are written with yaml.safe_dump; synthetic covers tests with
textwrap.dedent + Path.write_text.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import textwrap
from pathlib import Path
from typing import Optional

import yaml

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_MODULE_DIR = _REPO_ROOT / "scripts" / "build_orchestration"
_COMMIT_GUARDIAN_DIR = _REPO_ROOT / "scripts" / "commit_guardian"
_AC_STORE_DIR = _REPO_ROOT / "scripts" / "ac_store"
for _dir in (_MODULE_DIR, _AC_STORE_DIR):
    if str(_dir) not in sys.path:
        sys.path.insert(0, str(_dir))

import fast_lane  # noqa: E402

if str(_COMMIT_GUARDIAN_DIR) not in sys.path:
    sys.path.append(str(_COMMIT_GUARDIAN_DIR))

from check_done_proof import check_staged_done_proofs  # noqa: E402


def _write_ac(
    ac_root: Path,
    ac_id: str,
    *,
    level: str,
    work_status: str,
    depends_on: Optional[list] = None,
    covered_by: Optional[list] = None,
) -> Path:
    """Write one minimal AC record with yaml.safe_dump and return its path."""
    subdir = ac_root / "test-component"
    subdir.mkdir(parents=True, exist_ok=True)
    data: dict = {
        "id": ac_id,
        "title": f"Synthetic BO-2400f-9-ii AC {ac_id}",
        "component": "build-orchestration",
        "level": level,
        "status": "active",
        "work_status": work_status,
        "readiness": "approved",
        "priority": "medium",
        "estimated_complexity": "S",
        "depends_on": depends_on or [],
        "covered_by": covered_by or [],
        "amended_by": [],
        "implemented_by": [],
        "superseded_by": None,
    }
    path = subdir / f"{ac_id}.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def _work_status(ac_root: Path, ac_id: str) -> str:
    """Read an AC's work_status back off disk."""
    path = ac_root / "test-component" / f"{ac_id}.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))["work_status"]


def _write_passing_covers_test(test_root: Path, ac_id: str) -> None:
    """Write a passing pytest file whose test carries a covers tag for *ac_id*."""
    test_dir = test_root / "unit_tests" / "fastlane_covers"
    test_dir.mkdir(parents=True, exist_ok=True)
    for init in (test_root / "unit_tests" / "__init__.py", test_dir / "__init__.py"):
        if not init.exists():
            init.write_text("", encoding="utf-8")
    safe = ac_id.lower().replace("-", "_")
    tag = "# covers: " + ac_id
    code = textwrap.dedent(f"""\
        def test_covers_{safe}():
            {tag}
            assert True
    """)
    (test_dir / f"test_covers_{safe}.py").write_text(code, encoding="utf-8")


def _mark_done(ac_ids: list[str], ac_root: Path, test_root: Path) -> tuple[int, dict]:
    """Run the real ``mark_done`` command and return (exit code, parsed JSON).

    stdout is captured with redirect_stdout, not the capsys fixture: the
    reachability observer calls each test with no arguments.
    """
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        exit_code = fast_lane.main([
            "mark_done",
            "--ac-ids", ",".join(ac_ids),
            "--ac-root", str(ac_root),
            "--test-root", str(test_root),
        ])
    return exit_code, json.loads(buffer.getvalue().strip().splitlines()[-1])


def _hook_violations(ac_root: Path, test_root: Path) -> list[dict]:
    """Run the commit-time done-proof check over every record in the store."""
    paths = sorted((ac_root / "test-component").glob("*.yaml"))
    return check_staged_done_proofs(paths, test_root=test_root)


def _pulled_in_parent_store(tmp: str, *, parent_has_own_test: bool) -> tuple[Path, Path]:
    """Build the BO-4500c-1 shape: a claimed parent with unbuilt todo children."""
    ac_root = Path(tmp) / "docs" / "acceptance-criteria"
    test_root = Path(tmp) / "tests_root"
    _write_ac(ac_root, "ZZ-9901p", level="L2", work_status="in_progress",
              covered_by=["ZZ-9901p-i", "ZZ-9901p-ii"])
    _write_ac(ac_root, "ZZ-9901p-i", level="L3", work_status="todo")
    _write_ac(ac_root, "ZZ-9901p-ii", level="L3", work_status="todo")
    _write_ac(ac_root, "ZZ-9901a", level="L2", work_status="in_progress",
              depends_on=["ZZ-9901p"])
    _write_ac(ac_root, "ZZ-9901b", level="L3", work_status="in_progress")
    for ac_id in ("ZZ-9901a", "ZZ-9901b"):
        _write_passing_covers_test(test_root, ac_id)
    if parent_has_own_test:
        _write_passing_covers_test(test_root, "ZZ-9901p")
    return ac_root, test_root


def _assert_parent_deferred(ac_root: Path, test_root: Path, exit_code: int, result: dict) -> None:
    """The parent stays todo, the leaves are done, the run succeeds, the hook agrees."""
    assert exit_code == 0, f"mark_done must succeed; got {exit_code}, payload {result}"
    assert result["stale"] == [], f"the parent must not be reported stale: {result}"
    assert result["all_done"] is True, result
    assert "ZZ-9901p" not in result["marked_done"], result
    assert _work_status(ac_root, "ZZ-9901p") == "todo", "the parent must be left at todo"
    for leaf in ("ZZ-9901a", "ZZ-9901b"):
        assert _work_status(ac_root, leaf) == "done", f"{leaf} must be marked done"
    assert _hook_violations(ac_root, test_root) == []


def test_pulled_in_parent_with_unbuilt_children_stays_todo_and_run_succeeds() -> None:
    # covers: BO-2400f-9-ii
    """A parent with its own passing covers test is still not marked done (the incident)."""
    with tempfile.TemporaryDirectory() as tmp:
        ac_root, test_root = _pulled_in_parent_store(tmp, parent_has_own_test=True)
        exit_code, result = _mark_done(
            ["ZZ-9901p", "ZZ-9901a", "ZZ-9901b"], ac_root, test_root
        )
        _assert_parent_deferred(ac_root, test_root, exit_code, result)


def test_pulled_in_parent_without_own_test_is_not_reported_stale() -> None:
    # covers: BO-2400f-9-ii
    """A parent whose coverage gate fails because its children are unbuilt is not stale."""
    with tempfile.TemporaryDirectory() as tmp:
        ac_root, test_root = _pulled_in_parent_store(tmp, parent_has_own_test=False)
        exit_code, result = _mark_done(
            ["ZZ-9901p", "ZZ-9901a", "ZZ-9901b"], ac_root, test_root
        )
        _assert_parent_deferred(ac_root, test_root, exit_code, result)


def test_parent_whose_children_are_all_done_is_marked_done() -> None:
    # covers: BO-2400f-9-ii
    """Control: children built in the same call are flipped first, then the parent."""
    with tempfile.TemporaryDirectory() as tmp:
        ac_root = Path(tmp) / "docs" / "acceptance-criteria"
        test_root = Path(tmp) / "tests_root"
        _write_ac(ac_root, "ZZ-9902q", level="L2", work_status="in_progress",
                  covered_by=["ZZ-9902q-i", "ZZ-9902q-ii"])
        for child in ("ZZ-9902q-i", "ZZ-9902q-ii"):
            _write_ac(ac_root, child, level="L3", work_status="in_progress")
            _write_passing_covers_test(test_root, child)

        exit_code, result = _mark_done(
            ["ZZ-9902q", "ZZ-9902q-i", "ZZ-9902q-ii"], ac_root, test_root
        )

        assert exit_code == 0, f"mark_done must succeed; got {exit_code}, payload {result}"
        assert result["stale"] == [], result
        for ac_id in ("ZZ-9902q", "ZZ-9902q-i", "ZZ-9902q-ii"):
            assert _work_status(ac_root, ac_id) == "done", f"{ac_id} must be marked done"
        assert _hook_violations(ac_root, test_root) == []


# DECISION HISTORY
# ================================================================================
# - 2026-12-22 [python-coder]: Created for BO-2400f-9-ii (fast lane ships a run
#   whose build set holds a pulled-in parent with unbuilt children). New file
#   rather than an addition to test_fastlane_lifecycle_cli.py, which sits close
#   to its check-file-size limit. (#TICKETLESS reason=quick-fix-bo-2400f-9-ii)
