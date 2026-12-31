"""
MODULE: unit_tests/build_orchestration/_tq500g1xxv_fixtures.py
GOAL: Shared REAL sandbox and CLI drivers for the TQ-500g-1-xxv tests (the progress lines of
    scripts/build_orchestration/wrong_version_gate.py finish and the steps it calls).
BUSINESS CONTEXT: Every fixture is a real git repo (base commit without the fix, the fix and the
    strengthened tests uncommitted), a real AC store written with yaml.safe_dump, a real sweep
    list made by the record step and replies written with json.dumps. Error streams are read from
    the real processes, line by line with arrival times where the test is about timing.
ARCHITECTURE: Not a test file (leading underscore). Contract these helpers pin, because the AC
    fixes the fields but not the wording: a step line holds the step's name ("sweep", "prepar...",
    "as written" or "baseline", "record...") and the word "start" or "end"; a wrong-version line
    holds the name as in must_catch and "<n> of <total>"; a heartbeat holds, after the file name,
    the seconds in this step, the limit and the seconds since a test last finished, in that order;
    the progress file's path comes from the environment variable PROGRESS_ENV.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import IO

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1ix_fixtures as ix
import unit_tests.build_orchestration._tq500g3i_fixtures as sfx

PROGRESS_ENV = "LEAFCUTTER_GATE_PROGRESS_FILE"
TIMEOUT_ENV = "LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS"
AC_ID, WORK_KEY = ix.AC_ID, ix.WORK_KEY
RUNNER = ix.RUNNER
FILE_A, FILE_B = "tests/test_a.py", "tests/test_b.py"
W1, W2, W3 = "add drops the second number", "double triples", "negate keeps the sign"
NAMES = (W1, W2, W3)
STEPS = {"sweep": r"sweep", "preparation": r"prepar", "as written": r"as[ _-]written|baseline",
         "recording": r"record"}

_FIXED = "def add(a, b):\n    return a + b\n\n\ndef double(a):\n    return a * 2\n\n\ndef negate(a):\n    return -a\n"
_UNFIXED = "def add(a, b):\n    return 0\n\n\ndef double(a):\n    return 0\n\n\ndef negate(a):\n    return 0\n"
OLD_LINES = ("return a + b", "return a * 2", "return -a")
MARKERS = ("ALTMARKONE", "ALTMARKTWO", "ALTMARKTHREE")
_ALTERED = (f"return a  # {MARKERS[0]}", f"return a * 3  # {MARKERS[1]}", f"return a  # {MARKERS[2]}")

_HEAD = ("import sys\nfrom pathlib import Path\n\n"
         "sys.path.insert(0, str(Path(__file__).resolve().parent.parent))\nimport calc\n\n\n")
_TEST_A = (_HEAD + f"def test_add():\n    # covers: {AC_ID}\n    assert calc.add(2, 3) == 5\n\n\n"
           f"def test_double():\n    # covers: {AC_ID}\n    assert calc.double(4) == 8\n")
_TEST_B = _HEAD + f"def test_negate():\n    # covers: {AC_ID}\n    assert calc.negate(7) == -7\n"


def fix_repo(tmp: Path) -> sfx.Repo:
    """A sweep over test_a.py and test_b.py plus three owed wrong versions (all caught by the tests)."""
    root = tmp / "repo"
    gitfx.init_repo(root)
    sfx.write(root / ".gitignore", "__pycache__/\n")
    sfx.write(root / "calc.py", _UNFIXED)
    sfx.write(root / FILE_A, _TEST_A)
    sfx.write(root / FILE_B, _TEST_B)
    gitfx.commit_all(root, "base without the fix")
    repo = sfx.Repo(root, tmp / "ac_store")
    sfx.write(root / "calc.py", _FIXED)
    sfx.write(root / FILE_A, _TEST_A.replace("== 5\n", "== 5\n    assert calc.add(1, 1) == 2\n"))
    sfx.write(root / FILE_B, _TEST_B.replace("== -7\n", "== -7\n    assert calc.negate(1) == -1\n"))
    gitfx.write_ac_yaml(repo.ac_root, AC_ID, [
        {"name": test, "must_catch": [name], "in_scope_files": ["calc.py"]}
        for test, name in zip(("test_add", "test_double", "test_negate"), NAMES)])
    sfx.recorded(repo, [sfx.entry(FILE_A, "test_add"), sfx.entry(FILE_B, "test_negate")])
    return repo


def reply() -> str:
    """The test-breaker reply for the three names of :func:`fix_repo`."""
    entries = [ix.prep(n, ("calc.py", old, new)) for n, old, new in zip(NAMES, OLD_LINES, _ALTERED)]
    return json.dumps(ix.reply_obj(entries))


def slow_repo(tmp: Path, body: str) -> sfx.Repo:
    """A sweep-only repo: test_b.py in the working tree gains *body* in its second test; the base does not."""
    root = tmp / "repo"
    gitfx.init_repo(root)
    sfx.write(root / ".gitignore", "__pycache__/\n")
    sfx.write(root / FILE_A, "def test_a_one():\n    assert 1 == 1\n")
    base_b = "def test_b_quick():\n    assert 2 == 2\n\n\ndef test_b_slow():\n    assert 3 == 3\n"
    sfx.write(root / FILE_B, base_b)
    gitfx.commit_all(root, "base")
    repo = sfx.Repo(root, tmp / "ac_store")
    repo.ac_root.mkdir(parents=True, exist_ok=True)
    sfx.write(root / FILE_A, "def test_a_one():\n    assert 1 == 1\n    assert 4 == 4\n")
    sfx.write(root / FILE_B, base_b.replace("    assert 3 == 3\n", f"{body}    assert 3 == 3\n    assert 5 == 5\n"))
    sfx.recorded(repo, [sfx.entry(FILE_A, "test_a_one"), sfx.entry(FILE_B, "test_b_slow")])
    return repo


def env(extra: dict | None = None) -> dict:
    """The shared clean environment, without an inherited progress file, plus *extra*."""
    out = ix._env()  # noqa: SLF001 -- the one shared env builder
    out.pop(PROGRESS_ENV, None)
    out.update(extra or {})
    return out


def finish_cmd(repo: sfx.Repo, *, ac_ids: str | None = AC_ID) -> list[str]:
    cmd = [sys.executable, str(sfx.GATE), "finish", "--work-key", WORK_KEY, "--reply", "-",
           "--ac-root", str(repo.ac_root), "--test-root", str(repo.root), "--base-ref", "HEAD"]
    return cmd + (["--ac-ids", ac_ids] if ac_ids else [])


def run(cmd: list[str], repo: sfx.Repo, stdin: str = "", extra_env: dict | None = None):
    """Run *cmd* to the end; return the CompletedProcess with decoded streams."""
    raw = subprocess.run(cmd, cwd=repo.root, input=stdin.encode("utf-8"), capture_output=True,
                         timeout=600, env=env(extra_env))
    return subprocess.CompletedProcess(raw.args, raw.returncode, raw.stdout.decode("utf-8", "replace"),
                                       raw.stderr.decode("utf-8", "replace"))


def passed_finish(repo: sfx.Repo, extra_env: dict | None = None):
    """``finish`` on :func:`fix_repo`, required to pass; return ``(proc, JSON)``."""
    proc = run(finish_cmd(repo), repo, reply(), extra_env)
    out = ix.parse_one_json(proc, "gate")
    assert proc.returncode == 0 and out["gate_passed"] is True, (proc.returncode, out, proc.stderr[-800:])
    return proc, out


def find(lines: list[str], *patterns: str) -> list[str]:
    """The lines matching every one of *patterns* (case-insensitive)."""
    return [ln for ln in lines if all(re.search(p, ln, re.IGNORECASE) for p in patterns)]


def assert_start_and_end(stderr: str, step: str) -> None:
    lines = stderr.splitlines()
    for word in ("start", "end"):
        assert find(lines, STEPS[step], rf"\b{word}\b"), (
            f"no {word!r} line for the {step} step on the error stream: {stderr[-1500:]!r}")


class Live:
    """A running process whose error stream is read line by line, each line with its arrival time."""

    def __init__(self, cmd: list[str], repo: sfx.Repo, extra_env: dict | None = None) -> None:
        self.lines: list[tuple[float, str]] = []
        self.out: list[bytes] = []
        self.proc = subprocess.Popen(cmd, cwd=repo.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, env=env(extra_env))
        stdin, stdout, stderr = self.proc.stdin, self.proc.stdout, self.proc.stderr
        assert stdin and stdout and stderr
        stdin.close()  # an empty reply: nothing is owed
        self._threads = [threading.Thread(target=self._read_err, args=(stderr,), daemon=True),
                         threading.Thread(target=lambda: self.out.append(stdout.read()), daemon=True)]
        for thread in self._threads:
            thread.start()

    def _read_err(self, stream: IO[bytes]) -> None:
        for raw in iter(stream.readline, b""):
            self.lines.append((time.monotonic(), raw.decode("utf-8", "replace").rstrip()))

    def texts(self) -> list[str]:
        return [text for _at, text in list(self.lines)]

    def wait(self, timeout: float) -> int:
        code = self.proc.wait(timeout=timeout)
        for thread in self._threads:
            thread.join(timeout=30)
        return code

    def stdout_text(self) -> str:
        return b"".join(self.out).decode("utf-8", "replace")

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=30)
