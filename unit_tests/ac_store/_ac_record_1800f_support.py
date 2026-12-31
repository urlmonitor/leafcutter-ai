"""
MODULE: unit_tests/ac_store/_ac_record_1800f_support.py
GOAL: Shared helpers for the ACS-1800f red tests (the writer names the parent record and the files
    to stage, but never stages, commits or edits the parent).
BUSINESS CONTEXT: Every record is a frozen byte copy of a REAL store record (LF and CRLF derived by
    byte conversion), kept under tests/fixtures/ac_record_writer/. The writer is reached through its
    real command (subprocess), or through the test-owned seam runner that wraps the real command.
    Nothing is mocked.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_support import REPO_ROOT, STORE_REL, answer_of, frozen, load, variant  # noqa: E402

AC_RECORD_CLI = REPO_ROOT / "scripts" / "ac_store" / "ac_record.py"
SEAM_RUNNER = Path(__file__).resolve().parent / "ac_record_seam_runner_1800f.py"

PARENT_ID = "ACS-1100a-4"
CHILD_ID = "ACS-1100a-4-i"
STORE_REL.setdefault(PARENT_ID, "ac-store/ACS-1100-honest-coverage-answers/ACS-1100a-4.yaml")
STORE_REL.setdefault(CHILD_ID, "ac-store/ACS-1100-honest-coverage-answers/ACS-1100a-4-i.yaml")
STORE_PREFIX = "docs/acceptance-criteria/"
ENDINGS = ("lf", "crlf")
_GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
        "-c", "core.hooksPath=/dev/null"]


def git(root: Path, *args: str) -> str:
    """Run git in *root*; return stdout."""
    proc = subprocess.run([*_GIT, *args], cwd=str(root), capture_output=True, text=True, timeout=60, check=True)
    return proc.stdout


def make_family(parent: Path, ending: str = "lf", with_git: bool = False) -> Path:
    """Build <parent>/repo with the frozen parent and child records; optionally git init and commit all."""
    root = parent / "repo"
    for ac_id in (PARENT_ID, CHILD_ID):
        path = root / "docs" / "acceptance-criteria" / STORE_REL[ac_id]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(variant(frozen(ac_id), ending))
    if with_git:
        git(root, "init", "-q")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "baseline")
    return root


def record_file(root: Path, ac_id: str) -> Path:
    return root / "docs" / "acceptance-criteria" / STORE_REL[ac_id]


def store_rel(ac_id: str) -> str:
    """The store-relative POSIX location of a real record."""
    return STORE_REL[ac_id]


def repo_rel(ac_id: str) -> str:
    """The repository-relative POSIX location of a real record."""
    return STORE_PREFIX + STORE_REL[ac_id]


def set_args(ac_id: str, field: str, value: object) -> list[str]:
    return ["set-field", "--id", ac_id, "--field", field, "--value-json", json.dumps(value)]


def run_cmd(cwd: Path, args: list[str]) -> tuple[subprocess.CompletedProcess, dict]:
    """Run the real writer command as a subprocess; return (process, the one JSON answer)."""
    proc = subprocess.run([sys.executable, str(AC_RECORD_CLI), *args], cwd=str(cwd), capture_output=True,
                          text=True, timeout=120, check=False)
    return proc, answer_of(proc)


def run_seam(cwd: Path, spec: list[dict], args: list[str]) -> tuple[subprocess.CompletedProcess, dict]:
    """Run the real command through the test-owned seam runner."""
    proc = subprocess.run([sys.executable, str(SEAM_RUNNER), json.dumps(spec), *args], cwd=str(cwd),
                          capture_output=True, text=True, timeout=120, check=False)
    return proc, answer_of(proc)


def current_value(ending: str, ac_id: str, field: str) -> object:
    return load(variant(frozen(ac_id), ending)).get(field)


def assert_no_absolute_path(answer: dict, root: Path) -> None:
    text = json.dumps(answer)
    assert str(root) not in text, f"the answer carries an absolute path: {text}"
    assert str(root.resolve()) not in text, f"the answer carries an absolute path: {text}"
