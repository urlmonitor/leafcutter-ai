"""Support helpers for the TQ-100c family tests (default-enforce, tamper resistance).

Builds on the TQ-100b-1 helpers: the AC store comes from the real YAML
serializer, tests are written to disk and run through the production entry
points (pytest with the repository pytest.ini; the pre-pytest linkage-integrity
check as ``python -m``), and git history is made with real git.  Tag lines are
assembled by concatenation so this file carries no literal tag.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from unit_tests.ac_store import _tq_100b_1_support as sup

REPO_ROOT = sup.REPO_ROOT
TAG = sup.TAG
FAIL_BODY = "assert False, 'intentional'"
PASS_BODY = "assert True"


def write_test(
    suite: Path,
    func: str,
    ac_id: str | None = None,
    body: str = FAIL_BODY,
    decorators: tuple[str, ...] = (),
) -> Path:
    """Write test_<func>.py; tag it with *ac_id* when given, else leave it untagged."""
    suite.mkdir(parents=True, exist_ok=True)
    lines = ["import pytest", ""]
    lines += list(decorators)
    lines.append(f"def test_{func}():")
    if ac_id:
        lines.append(f"    {TAG}{ac_id}")
    lines.append(f"    {body}")
    path = suite / f"test_{func}.py"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run_check(test_root: Path, store: Path) -> subprocess.CompletedProcess:
    """Run the pre-pytest linkage-integrity check exactly as a gate would."""
    return subprocess.run(
        [
            sys.executable, "-m", "scripts.ac_store.linkage_integrity_check",
            "--test-root", str(test_root), "--ac-store-root", str(store),
        ],
        capture_output=True, text=True, timeout=120, cwd=str(REPO_ROOT),
    )


def combined(result: subprocess.CompletedProcess) -> str:
    return (result.stdout or "") + "\n" + (result.stderr or "")


def lines_naming(result: subprocess.CompletedProcess, token: str) -> list[str]:
    return [ln for ln in combined(result).splitlines() if token in ln]


def git(repo: Path, *args: str) -> str:
    """Run real git in *repo* with a fixed identity and no signing."""
    proc = subprocess.run(
        ["git", "-c", "user.name=tq", "-c", "user.email=tq@example.invalid",
         "-c", "commit.gpgsign=false", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=60, check=True,
    )
    return proc.stdout


def init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-q", "-b", "main")


def commit_all(repo: Path, message: str) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
