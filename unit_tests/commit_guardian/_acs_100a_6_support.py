"""
MODULE: unit_tests/commit_guardian/_acs_100a_6_support.py
GOAL: Shared setup for the ACS-100a-6 tests of check_ac_dangling_refs.py: throwaway git
    repositories, AC records written with yaml.safe_dump, the hook as a real subprocess,
    and assertions over the finding lines it prints.
BUSINESS CONTEXT: A change must not leave a depends_on or expects_from reference without
    its record. A missing script also exits non-zero, so every refusal is asserted by its
    finding lines and never by the exit code alone.
ARCHITECTURE: GIT_* and HOOK_* variables are removed from the child environment so that a
    run from inside a commit hook still acts on the temporary repository. Finding lines are
    read with parse_findings of scripts/ac_store/whole_store_report.py, the real consumer.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

from scripts.ac_store.whole_store_report import parse_findings

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK = REPO_ROOT / "templates" / "scripts" / "commit_guardian" / "check_ac_dangling_refs.py"
STORE = "docs/acceptance-criteria"
FOLDER = f"{STORE}/ac-store/ZZ-100-fixture"


def env() -> dict[str, str]:
    """Return the environment for child processes, free of inherited git and hook state."""
    return {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "HOOK_"))}


def git(repo: Path, *args: str) -> str:
    """Run git in *repo*, fail loudly, and return stdout."""
    proc = subprocess.run(
        ["git", *args], cwd=repo, env=env(), capture_output=True, text=True, timeout=60, check=False
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stdout}{proc.stderr}"
    return proc.stdout.strip()


def new_repo(root: Path) -> Path:
    """Create an empty repository on branch main with no git hooks."""
    repo = root / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    for key, value in (
        ("user.name", "t"),
        ("user.email", "t@localhost"),
        ("core.autocrlf", "false"),
        ("core.hooksPath", ".git/no-hooks"),
        ("commit.gpgsign", "false"),
    ):
        git(repo, "config", key, value)
    return repo


def commit(repo: Path, message: str = "c") -> str:
    """Stage everything and commit it; return the new commit id."""
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def rel(ac_id: str) -> str:
    """Return the default repo-relative path of the record *ac_id*."""
    return f"{FOLDER}/{ac_id}.yaml"


def write(
    repo: Path,
    ac_id: str | None,
    depends_on: list[str] | None = None,
    expects_from: object = None,
    path: str | None = None,
    **extra: object,
) -> str:
    """Write one AC record with yaml.safe_dump and return its repo-relative path.

    ``ac_id=None`` writes a record without an id; *path* is then required.
    """
    target = path or rel(str(ac_id))
    record: dict[str, object] = {} if ac_id is None else {"id": ac_id}
    record.update(
        {
            "title": f"Fixture record {ac_id}",
            "component": "ac-store",
            "status": "active",
            "criteria": "Given a fixture store\nWhen it is read\nThen nothing else happens\n" * 3,
            "depends_on": depends_on or [],
            "expects_from": expects_from,
        }
    )
    record.update(extra)
    full = repo / target
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_bytes(yaml.safe_dump(record, sort_keys=False).encode("utf-8"))
    return target


def expects(ac_id: str) -> dict[str, str]:
    """Return one expects_from mapping."""
    return {"ac_id": ac_id, "contract": "fixture contract"}


def run_hook(repo: Path) -> subprocess.CompletedProcess[str]:
    """Run the real check script as a subprocess with *repo* as working directory."""
    return subprocess.run(
        [sys.executable, str(HOOK)],
        cwd=repo, env=env(), capture_output=True, text=True, timeout=120, check=False,
    )


def output(result: subprocess.CompletedProcess[str]) -> str:
    """Return stdout and stderr together."""
    return f"{result.stdout}\n{result.stderr}"


def findings(text: str) -> list[tuple[str, str]]:
    """Return (path, message) for every line that starts with exactly two spaces and a store path."""
    return parse_findings([ln for ln in text.splitlines() if ln.startswith(f"  {STORE}/")])


def names(message: str, ac_id: str) -> bool:
    """Say whether *message* holds *ac_id* as a whole token."""
    return re.search(rf"(?<![\w-]){re.escape(ac_id)}(?![\w-])", message) is not None


def assert_refused(
    result: subprocess.CompletedProcess[str], expected: list[tuple[str, str, str]]
) -> None:
    """Assert a non-zero exit and exactly one line per (path, field, missing id) in *expected*."""
    text = output(result)
    found = findings(text)
    report = f"exit {result.returncode}, output:\n{text}"
    assert result.returncode != 0, f"not refused; {report}"
    assert sorted(p for p, _ in found) == sorted(p for p, _, _ in expected), (
        f"expected lines for {sorted(p for p, _, _ in expected)}; {report}"
    )
    for path, field, missing in expected:
        hits = [m for p, m in found if p == path and field in m and names(m, missing)]
        assert len(hits) == 1, f"no single line for {path} naming {field} and {missing}; {report}"


def assert_passed(result: subprocess.CompletedProcess[str]) -> None:
    """Assert exit 0 and no finding line."""
    text = output(result)
    assert result.returncode == 0, f"expected a pass, exit {result.returncode}, output:\n{text}"
    assert findings(text) == [], f"a passing run printed findings:\n{text}"
