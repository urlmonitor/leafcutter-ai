"""Shared support for the TQ-700e-2 family: cut-short runs of the shared test-run step.

Builds the throwaway projects the scenarios name (a fast test followed by a slow one, a test
that kills its own pytest process, a test that kills its xdist worker) and reads per-test
entries out of the step's one JSON answer. The step is always driven as its DEPLOYED copy from
the shared reference layout, through ``_tq700g1_support.run_step``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

TIMEOUT_FILE = (
    "import time\n\n\n"
    "def test_fast():\n    assert 1 + 1 == 2\n\n\n"
    "def test_slow():\n    time.sleep(30)\n"
)
KILL_SELF_FILE = (
    "import os\nimport signal\n\n\n"
    "def test_first():\n    assert True\n\n\n"
    "def test_second():\n    os.kill(os.getpid(), signal.SIGKILL)\n\n\n"
    "def test_third():\n    assert True\n"
)
KILL_WORKER_FILE = (
    "import os\nimport signal\n\n\n"
    "def test_ok_a():\n    assert True\n\n\n"
    "def test_w():\n    os.kill(os.getpid(), signal.SIGKILL)\n\n\n"
    "def test_ok_b():\n    assert True\n"
)
FAILING_ID_KEYS = ("failing", "failing_ids", "failing_nodeids", "failed_ids", "failed_nodeids",
                   "failures")


def timeout_request(tmp_path: Path, budget: str = "5") -> list[str]:
    root = S.make_project(tmp_path / "t", {"test_t.py": TIMEOUT_FILE})
    return S.path_request(root, "tests/test_t.py", "--budget-seconds", budget)


def kill_request(tmp_path: Path) -> list[str]:
    root = S.make_project(tmp_path / "k", {"test_k.py": KILL_SELF_FILE})
    return S.path_request(root, "tests/test_k.py")


def worker_request(tmp_path: Path) -> list[str]:
    root = S.make_project(tmp_path / "w", {"test_w.py": KILL_WORKER_FILE},
                          ini="[pytest]\naddopts = -n 2\n")
    return S.path_request(root, "tests/test_w.py")


def answer_of(layout: Path, args: list[str]) -> tuple[dict, int]:
    proc = S.run_step(layout, args)
    return S.one_object(proc), proc.returncode


def entry(answer: dict, function: str) -> dict:
    """The per-test entry for *function*; fails with the whole answer when it is absent."""
    found = [t for t in answer["tests"] if t.get("function") == function
             or t["nodeid"].endswith("::" + function)]
    assert len(found) == 1, (function, answer)
    return found[0]


def no_failed_anywhere(answer: dict) -> None:
    """No per-test failed entry and no failing-ids list in the answer."""
    assert answer["tests"], ("a run with no per-test entries proves nothing", answer)
    assert all(t["outcome"] != "failed" for t in answer["tests"]), answer
    for key in FAILING_ID_KEYS:
        assert not answer.get(key), (key, answer)
