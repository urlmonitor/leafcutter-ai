"""Tests for BO-3500d-4 -- the buildability report is a view, not a verdict.

Every test executes a real path (in-process report builder or the real
``fast_lane.py`` CLI as a subprocess) and compares observed behaviour or
on-disk bytes. No test greps source for the absence of a reference.

Fixtures come from ``yaml.safe_dump`` via ``_bo3500d_support``.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

_SUPPORT_PATH = Path(__file__).resolve().parent / "_bo3500d_support.py"
_spec = importlib.util.spec_from_file_location("_bo3500d_support", _SUPPORT_PATH)
assert _spec is not None and _spec.loader is not None
S = importlib.util.module_from_spec(_spec)
sys.modules["_bo3500d_support"] = S
_spec.loader.exec_module(S)


def _project(tmp_path: Path, *, poor: bool = False) -> tuple[Path, Path]:
    """A project dir holding a store, plus a stray working-tree file."""
    project = tmp_path / "project"
    ac_root = project / "docs" / "acceptance-criteria"
    ac_root.mkdir(parents=True)
    S.write_known_split(ac_root)
    if poor:
        for i in range(30):
            S.write_ac(ac_root, f"FLP-{i:03d}", work_status="todo", assigned_agent="sql-coder")
    (project / "notes.txt").write_text("working tree file\n", encoding="utf-8")
    return project, ac_root


def _snapshot(root: Path) -> dict[str, str]:
    """Relative path -> sha256 for every file under *root* (the whole tree)."""
    out: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            out[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def _env(extra: dict | None = None) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        env.update(extra)
    return env


def _cli(*argv: str, cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(S.FAST_LANE_PY), *argv],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(cwd),
        env=env or _env(),
    )


def _produce_report(project: Path, ac_root: Path, env: dict | None = None) -> dict:
    proc = _cli(S.REPORT_SUBCOMMAND, "--ac-root", str(ac_root), cwd=project, env=env)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _decisions(project: Path, ac_root: Path, env: dict | None = None) -> dict:
    """Run the build-run decision paths that exist today; return exits and outputs."""
    ids = "FLR-B1,FLR-B2"
    runs = {
        "check_producibility": ("check_producibility", "--ac-ids", ids, "--ac-root", str(ac_root)),
        "dispatch_plan": ("dispatch_plan", "--ac-ids", ids, "--ac-root", str(ac_root)),
        "select_connected": ("select_connected", "--ac", "FLR-B1", "--ac-root", str(ac_root)),
        "select_batch": ("select_batch", "--ac-root", str(ac_root), "--limit", "3"),
        "roster": ("roster",),
    }
    result: dict = {}
    for name, argv in runs.items():
        proc = _cli(*argv, cwd=project, env=env)
        result[name] = (proc.returncode, proc.stdout)
    return result


def test_store_and_worktree_bytes_identical_after_producing_the_report(tmp_path):
    # covers: BO-3500d-4
    # angle: real_artifact
    """Hash the whole project (store + working tree) around one real report run."""
    project, ac_root = _project(tmp_path)
    before = _snapshot(project)
    assert len(before) == len(S.KNOWN_SPLIT) + 1  # exact: every record + the stray file

    report = _produce_report(project, ac_root)

    assert report["backlog_counted"] == S.BACKLOG  # the report really ran over the store
    assert _snapshot(project) == before


def test_producing_the_report_twice_leaves_the_same_state(tmp_path):
    # covers: BO-3500d-4
    # angle: criterion
    """State after two reports equals state after one (and after none)."""
    project, ac_root = _project(tmp_path)
    initial = _snapshot(project)

    _produce_report(project, ac_root)
    after_one = _snapshot(project)
    _produce_report(project, ac_root)
    after_two = _snapshot(project)

    assert after_one == after_two
    assert after_two == initial


def test_build_run_decisions_identical_with_and_without_the_report(tmp_path):
    # covers: BO-3500d-4
    # angle: seam
    """Run the real decision paths with a produced report and without one; the exits and
    outputs match, and the decision subprocesses never invoke the report entry point."""
    project, ac_root = _project(tmp_path / "absent")
    absent = _decisions(project, ac_root)

    project2, ac_root2 = _project(tmp_path / "present")
    spy_env, marker = S.install_report_spy(tmp_path / "spy")
    spy_env["PYTHONDONTWRITEBYTECODE"] = "1"
    _produce_report(project2, ac_root2, env=spy_env)
    assert S.spy_calls(marker) == 1  # the report was produced (control)
    calls_after_report = S.spy_calls(marker)
    present = _decisions(project2, ac_root2, env=spy_env)

    normalise = lambda d, root: {k: (rc, out.replace(str(root), "<ROOT>")) for k, (rc, out) in d.items()}  # noqa: E731
    assert normalise(absent, ac_root) == normalise(present, ac_root2)
    assert S.spy_calls(marker) == calls_after_report  # no decision path consulted the report
    assert any(rc == 0 for rc, _ in present.values())  # decisions actually ran


def test_no_gate_compares_the_coverage_figure_to_a_threshold(tmp_path):
    # covers: BO-3500d-4
    # angle: failure
    """A report showing a very poor figure blocks, fails and delays nothing."""
    project, ac_root = _project(tmp_path, poor=True)
    report = _produce_report(project, ac_root)
    assert report["unbuildable"]["share"] > 0.75  # the figure really is poor

    decisions = _decisions(project, ac_root)

    assert decisions["check_producibility"][0] == 0
    assert json.loads(decisions["check_producibility"][1])["producible"] is True
    assert decisions["dispatch_plan"][0] == 0
    assert decisions["select_connected"][0] == 0
    assert decisions["select_batch"][0] == 0


def test_report_opens_no_pull_request(tmp_path):
    # covers: BO-3500d-4
    # angle: failure
    """With git and gh on PATH, producing the report makes no commit, no branch, no gh call,
    and no changelog entry."""
    project, ac_root = _project(tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "fixture"],
        cwd=project, check=True, capture_output=True,
    )
    log = tmp_path / "gh_calls.txt"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_gh = bin_dir / "gh"
    fake_gh.write_text(f"#!/bin/sh\necho \"$@\" >> '{log}'\nexit 0\n", encoding="utf-8")
    fake_gh.chmod(fake_gh.stat().st_mode | stat.S_IEXEC)
    env = _env({"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"})

    def git(*a: str) -> str:
        return subprocess.run(["git", *a], cwd=project, capture_output=True, text=True).stdout

    head, branches, status = git("rev-parse", "HEAD"), git("branch", "-a"), git("status", "--porcelain")
    report = _produce_report(project, ac_root, env=env)

    assert report["backlog_counted"] == S.BACKLOG
    assert git("rev-parse", "HEAD") == head
    assert git("branch", "-a") == branches
    assert git("status", "--porcelain") == status == ""
    assert not log.exists()
    assert not (project / "docs" / "changelog").exists()


def test_report_subcommand_run_as_a_subprocess_writes_nothing(tmp_path):
    # covers: BO-3500d-4
    # angle: reachability
    """Real subprocess of fast_lane.py buildability-report: exit 0, JSON consumed, store bytes unchanged."""
    project, ac_root = _project(tmp_path)
    before = _snapshot(ac_root)

    proc = _cli(S.REPORT_SUBCOMMAND, "--ac-root", str(ac_root), cwd=project)

    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["buildable"]["count"] == S.BUILDABLE
    assert report["unbuildable"]["count"] == S.UNBUILDABLE
    assert _snapshot(ac_root) == before
