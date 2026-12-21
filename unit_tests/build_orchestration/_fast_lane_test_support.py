"""
MODULE: unit_tests/build_orchestration/_fast_lane_test_support.py
GOAL: Shared git / worktree / AC-writing fixture helpers for the fast_lane
      test files (test_bo2400a_fast_lane.py, test_bo2400a_3_amended_red_baseline.py,
      test_fast_lane_cli.py), which previously each carried their own copy.
BUSINESS CONTEXT: One definition per helper keeps those test files under the
      commit-guardian file-size limit without altering any test behaviour.
ARCHITECTURE: Test-support only (no tests collected).  Consumers import the
      helpers under their historic private names.
"""
from __future__ import annotations

import subprocess
import textwrap
from pathlib import Path

import yaml


def _write_approved_ac(
    ac_root: Path,
    ac_id: str,
    *,
    priority: str = "medium",
    estimated_complexity: str = "S",
    work_status: str = "todo",
    depends_on: list | None = None,
) -> Path:
    """Write a minimal approved, active, leaf L2 AC YAML via yaml.safe_dump.

    Args:
        ac_root: Root directory of the synthetic AC store.
        ac_id: Identifier for the AC.
        priority: AC priority field ("critical", "high", "medium", "low").
        estimated_complexity: AC complexity field ("S", "M", "L", "XL").
        work_status: AC work status ("todo", "done").
        depends_on: List of AC ids this AC depends on (default: empty).

    Returns:
        Path to the written YAML file.
    """
    subdir = ac_root / "test-component"
    subdir.mkdir(parents=True, exist_ok=True)
    path = subdir / f"{ac_id}.yaml"
    data: dict = {
        "id": ac_id,
        "title": f"Synthetic test AC {ac_id}",
        "component": "build-orchestration",
        "level": "L2",
        "status": "active",
        "work_status": work_status,
        "readiness": "approved",
        "priority": priority,
        "estimated_complexity": estimated_complexity,
        "depends_on": depends_on if depends_on is not None else [],
        "amended_by": [],
        "covered_by": [],
        "implemented_by": [],
        "superseded_by": None,
    }
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def _write_test_file(test_root: Path, filename: str, content: str) -> Path:
    """Write a Python test file to test_root using textwrap.dedent."""
    test_root.mkdir(parents=True, exist_ok=True)
    path = test_root / filename
    path.write_text(textwrap.dedent(content), encoding="utf-8")
    return path


def _run_git(args: list[str], cwd: Path) -> str:
    """Run a git subcommand in *cwd* and return stdout; raise AssertionError on failure."""
    result = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, timeout=30
    )
    if result.returncode != 0:
        raise AssertionError(  # noqa: TRY003
            f"git {' '.join(args)} failed in {cwd} (exit {result.returncode}): "
            f"{result.stderr}"
        )
    return result.stdout


def _write(path: Path, content: str) -> None:
    """Write dedented *content* to *path*, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content), encoding="utf-8")


def _configure_identity(path: Path) -> None:
    """Set a throwaway committer identity and disable autocrlf in repo *path*."""
    _run_git(["config", "user.email", "test-writer@example.com"], cwd=path)
    _run_git(["config", "user.name", "Test Writer"], cwd=path)
    _run_git(["config", "core.autocrlf", "false"], cwd=path)


def _init_repo(path: Path) -> None:
    """Initialise an empty git repo (branch main, throwaway identity) at *path*."""
    path.mkdir(parents=True, exist_ok=True)
    _run_git(["init", "-b", "main", "-q"], cwd=path)
    _configure_identity(path)


def _commit_all(path: Path, message: str) -> None:
    """Stage everything in repo *path* and commit it with *message*."""
    _run_git(["add", "-A"], cwd=path)
    _run_git(["commit", "-q", "-m", message], cwd=path)


def _make_git_worktree(tmp_root: Path, base_files: dict[str, str] | None = None) -> Path:
    """Create an origin repo with *base_files* committed, clone it, return the clone.

    verify_red_baseline (amended 2026-08-17) requires its test_root to be
    inside a git worktree with an ``origin/main`` remote-tracking ref.  After
    `git clone`, HEAD == origin/main, so any file written into the clone
    afterwards and left uncommitted is, by construction, absent from the
    merge-base and classified newly-added.  This mirrors the real fast-lane
    worktree (always a fresh clone off origin/main).

    Args:
        tmp_root: Parent directory to create "origin" and "work" subdirs in.
        base_files: Optional repo-relative path -> (dedented) content to commit
            into the origin repo before cloning.  When empty/None, a
            placeholder README is committed so the initial commit is non-empty.

    Returns:
        Path to the cloned "work" worktree.
    """
    origin_dir = tmp_root / "origin"
    _init_repo(origin_dir)
    for rel_path, content in (base_files or {"README.md": "placeholder\n"}).items():
        _write(origin_dir / rel_path, content)
    _commit_all(origin_dir, "base")

    work_dir = tmp_root / "work"
    _run_git(["clone", "-q", str(origin_dir), str(work_dir)], cwd=tmp_root)
    _configure_identity(work_dir)
    return work_dir


def _tag_names(entries: list[dict] | None) -> set[str]:
    """Return the set of trailing '::func_name' suffixes present in *entries*."""
    out: set[str] = set()
    for entry in entries or []:
        nodeid = str(entry.get("nodeid", ""))
        if "::" in nodeid:
            out.add(nodeid.rsplit("::", 1)[-1])
    return out
