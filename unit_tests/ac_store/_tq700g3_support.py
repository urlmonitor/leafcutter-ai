"""Shared support for the TQ-700g-3 tests of the shared answer reader.

The module under test is ``scripts/ac_store/run_tests_answer.py``. These tests pin its contract:

* ``read_answer(reply_text)`` returns a dict. An unreadable reply gives exactly the keys
  ``outcome`` ("error"), ``reason`` ("answer_unreadable") and ``raw_reply`` (the reply, verbatim);
  it has no ``failing_tests`` key and no ``tests`` key at all. A readable answer is returned with
  its ``outcome``, ``reason`` and ``tests`` entries as typed values.
* As a command, ``run_tests_answer.py`` reads one reply from standard input and prints the result of
  ``read_answer`` as one JSON object on standard output.

Every test drives the DEPLOYED copy from the shared reference layout (TQ-600a) as a subprocess.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

READER_REL = Path(".leafcutter") / "scripts" / "ac_store" / "run_tests_answer.py"

UNREADABLE_FIELDS_BANNED = ("failing_tests", "tests")

TRUNCATED = '{"outcome": "pa'
TRACEBACK = (
    "Traceback (most recent call last):\n"
    '  File "run_tests.py", line 1, in <module>\n'
    "RuntimeError: boom\n"
)
EMPTY = ""

PASSING_T1 = "def test_t1():\n    assert 1 == 2\n"


def reader_script(layout: Path) -> Path:
    script = Path(layout) / READER_REL
    assert script.is_file(), f"deployed answer reader is missing: {script}"
    return script


def read(layout: Path, reply: str) -> tuple[dict, subprocess.CompletedProcess]:
    """Feed *reply* to the deployed reader on stdin; return (result object, finished process)."""
    proc = subprocess.run(
        [sys.executable, str(reader_script(layout))], input=reply, capture_output=True,
        text=True, timeout=120, check=False,
    )
    assert proc.stdout.strip(), f"reader printed nothing; stderr was:\n{proc.stderr}"
    result = json.loads(proc.stdout)
    assert isinstance(result, dict), result
    return result, proc


def real_failing_reply(layout: Path, tmp_path: Path) -> str:
    """The deployed step's own stdout for a project whose one test, t1, fails."""
    root = S.make_project(tmp_path / "proj", {"test_t1.py": PASSING_T1.replace("test_t1", "t1")},
                          ini="[pytest]\npython_functions = t1 test_*\n")
    proc = S.run_step(layout, S.path_request(root, "tests/test_t1.py"))
    assert proc.returncode == 1, (proc.returncode, proc.stdout, proc.stderr)
    return proc.stdout


def unreadable_replies(layout: Path, tmp_path: Path) -> dict[str, str]:
    """The three unreadable replies; the truncated one is a real step answer cut short."""
    good = real_failing_reply(layout, tmp_path)
    return {"empty": EMPTY, "truncated": TRUNCATED, "traceback": TRACEBACK,
            "real_cut_short": good[: len(good) // 2]}


def assert_unreadable(result: dict, reply: str, label: str) -> None:
    assert result.get("outcome") == "error", (label, result)
    assert result.get("outcome") != "passed", (label, result)
    assert result.get("reason") == "answer_unreadable", (label, result)
    assert result.get("raw_reply") == reply, (label, result)
