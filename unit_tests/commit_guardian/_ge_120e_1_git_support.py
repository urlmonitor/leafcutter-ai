"""Shared real-git fixtures for the GE-120e-1-iv and GE-120e-1-v suites.

Every repository here is a standalone temporary repository built with real git,
and the check under test always runs as a separate Python process with no
HOOK_TEST_DIFF, so the diff it judges comes from git itself.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CHECK = REPO_ROOT / "templates" / "scripts" / "commit_guardian" / "check_contract_shrinking.py"

PROD_REL = "src/app.py"
TEST_REL = "unit_tests/test_probe.py"
INCOMING_TEST_REL = "unit_tests/test_incoming.py"
# Sorts before the production and test files, so their hunks follow these bytes.
NOTES_REL = "aaa_notes.txt"

# U+201D (E2 80 9D), U+2190 (E2 86 90) and one raw 0x97 that is not valid UTF-8.
NON_ASCII_BYTES = b"quote \xe2\x80\x9d\narrow \xe2\x86\x90\nraw \x97 byte\n"

_BASE_TEST = "def test_probe():\n    assert True\n"
_SKIPPED_TEST = 'def test_probe():\n    pytest.skip("not now")\n    assert True\n'
_EDITED_TEST = "def test_probe():\n    assert 1 == 1\n"


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Environment whose locale encoding is not UTF-8 and has no override."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_") and key not in ("PYTHONIOENCODING", "HOOK_TEST_DIFF")
    }
    env.update(
        PYTHONUTF8="0",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="GE-120e-1 fixture",
        GIT_AUTHOR_EMAIL="ge120e1-fixture@example.com",
        GIT_COMMITTER_NAME="GE-120e-1 fixture",
        GIT_COMMITTER_EMAIL="ge120e1-fixture@example.com",
    )
    if sys.platform != "win32":
        env.update(LC_ALL="C", PYTHONCOERCECLOCALE="0")
    env.update(extra or {})
    return env


def git(root: Path, *args: str) -> bytes:
    """Run git in *root*; a failing fixture step raises."""
    done = subprocess.run(
        ["git", *args], cwd=str(root), capture_output=True, check=True,
        timeout=60, env=child_env(),
    )
    return done.stdout


def write(root: Path, rel: str, content: str | bytes) -> None:
    """Write *content* to *rel* byte for byte."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))


def commit_all(root: Path, message: str) -> None:
    """Stage everything and commit it."""
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def make_base_repo(root: Path) -> Path:
    """Create a repository holding one production file and one test file."""
    root.mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "core.autocrlf", "false")
    write(root, PROD_REL, "VALUE = 1\n")
    write(root, TEST_REL, _BASE_TEST)
    write(root, INCOMING_TEST_REL, "def test_incoming():\n    assert True\n")
    write(root, NOTES_REL, "notes\n")
    commit_all(root, "base")
    return root


def commit_non_ascii_test(root: Path) -> None:
    """Commit a test named with U+0142; stage_change() then deletes that test.

    Its name comes out right in the report only when the diff was read as UTF-8.
    """
    write(root, TEST_REL, _BASE_TEST + "\n\ndef test_\u0142():\n    assert True\n")
    commit_all(root, "add a test with a non-ASCII name")


def stage_change(root: Path, *, weaken: bool = True, non_ascii: bool = False) -> None:
    """Stage a production change plus either an added skip or a harmless test edit."""
    if non_ascii:
        write(root, NOTES_REL, NON_ASCII_BYTES)
    write(root, PROD_REL, "VALUE = 2\n")
    write(root, TEST_REL, _SKIPPED_TEST if weaken else _EDITED_TEST)
    git(root, "add", "-A")
    if non_ascii:
        staged = git(root, "diff", "--cached")
        for wanted in (b"\xe2\x80\x9d", b"\xe2\x86\x90", b"\x97"):
            if wanted not in staged:
                raise RuntimeError(f"fixture: {wanted!r} is not in the staged diff")


def start_merge(root: Path, incoming: dict[str, str], *, author_commit: bool = True) -> None:
    """Leave the merge of an incoming branch into HEAD in progress.

    With *author_commit* False the author has nothing of their own in the merge.
    """
    current = git(root, "rev-parse", "--abbrev-ref", "HEAD").decode("ascii", "replace").strip()
    git(root, "checkout", "-q", "-b", "incoming")
    for rel, content in incoming.items():
        write(root, rel, content)
    commit_all(root, "incoming work")
    git(root, "checkout", "-q", current)
    if author_commit:
        write(root, "author_side.txt", "diverged\n")
        commit_all(root, "author work before the merge")
    git(root, "merge", "-q", "--no-commit", "--no-ff", "incoming")


def run_python(args: list[str], cwd: Path, extra: dict[str, str] | None = None):
    """Run a Python process and decode both streams leniently."""
    done = subprocess.run(
        [sys.executable, *args], cwd=str(cwd), capture_output=True,
        check=False, timeout=60, env=child_env(extra),
    )
    return subprocess.CompletedProcess(
        done.args, done.returncode,
        done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace"),
    )


def run_check(cwd: Path, extra: dict[str, str] | None = None):
    """Run the real check as __main__ from *cwd*."""
    return run_python([str(CHECK)], cwd, extra)


def weakened_files(stdout: str) -> list[str]:
    """Return the paths listed under 'Test files weakened:' in the report."""
    lines = stdout.splitlines()
    if "Test files weakened:" not in lines:
        return []
    found: list[str] = []
    for line in lines[lines.index("Test files weakened:") + 1:]:
        if not line.startswith("  - "):
            break
        found.append(line[4:])
    return found
