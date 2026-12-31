"""DK-900b-6-i: the measuring command replays merges from the state before each merge."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

# covers: DK-900b-6-i

ROOT = Path(__file__).resolve().parents[5]
MODULE = "kernel.graphs.build_run.file_choice.measure"


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
        cwd=repo, check=True, capture_output=True, text=True)
    return done.stdout.strip()


def _record(ac_id: str, criteria: str, status: str) -> dict:
    return {"id": ac_id, "title": "A thing", "level": "L2", "readiness": "approved",
            "work_status": status, "component": "x", "criteria": criteria, "it_requirements": []}


def _write(repo: Path, rel: str, text: str) -> None:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _write_record(repo: Path, rec: dict) -> None:
    _write(repo, f"docs/acceptance-criteria/c/{rec['id']}.yaml", yaml.safe_dump(rec, sort_keys=True))


def _merge(repo: Path, branch: str, edits) -> None:
    _git(repo, "checkout", "-b", branch)
    edits()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", branch)
    _git(repo, "checkout", "main")
    _git(repo, "merge", "--no-ff", branch, "-m", f"merge {branch}")


def _build(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _write(repo, "pkg/alpha.py", "def a():\n    return 'alpha_feature'\n")
    _write(repo, "pkg/beta.py", "def b():\n    return 'beta_feature'\n")
    _write(repo, "pkg/gamma.py", "def g():\n    return 0\n")
    _write(repo, "tests/test_alpha.py", "def test_a():\n    pass\n")
    for i in range(10):
        _write(repo, f"pkg/fill{i}.py", f"def fill_{i}():\n    return {i}\n")
    _write_record(repo, _record("AB-200a", "Then alpha_feature works", "open"))
    _write_record(repo, _record("AB-200b", "Then beta_feature works", "open"))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "base")

    def first() -> None:
        _write_record(repo, _record("AB-200a", "Then alpha_feature works and gamma_secret", "done"))
        _write(repo, "pkg/alpha.py", "def a():\n    return 'alpha_feature'\n# changed\n")
        _write(repo, "pkg/gamma.py", "def g():\n    return 'gamma_secret'\n")
        _write(repo, "pkg/new_added.py", "def n():\n    return 'alpha_feature'\n")
        _write(repo, "tests/test_alpha.py", "def test_a():\n    assert True\n")

    def second() -> None:
        _write_record(repo, _record("AB-200b", "Then beta_feature works", "done"))
        _write(repo, "pkg/beta.py", "def b():\n    return 'beta_feature'\n# changed\n")

    _merge(repo, "feat1", first)
    _merge(repo, "feat2", second)
    return repo, _git(repo, "rev-parse", "HEAD")


def test_the_measuring_command_reads_the_state_before_each_merge(tmp_path):
    # covers: DK-900b-6-i
    # angle: criterion
    repo, end = _build(tmp_path)
    env = {**os.environ, "PYTHONPATH": str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")}

    done = subprocess.run(
        [sys.executable, "-m", MODULE, "--repo", str(repo), "--end", end, "--since", "2000-01-01"],
        cwd=ROOT, env=env, capture_output=True, text=True)

    assert done.returncode == 0, "the measuring command exited non-zero"
    data = json.loads(done.stdout)
    assert data["cases"] == 2
    # existing, non-test files changed: alpha, gamma (case 1), beta (case 2); the added file
    # and the changed test file are not counted
    assert data["files"] == 3, "added and test files must not be counted"
    # gamma is only findable through text the merge itself added, so it is not found
    assert data["found"] == 2, "the search must read the state before the merge"
    assert abs(data["share"] - 2 / 3) < 0.01
