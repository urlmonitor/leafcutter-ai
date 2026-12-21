"""Shared support for the TQ-700e-3 family: collection errors and setup/teardown errors.

Builds the throwaway project the scenarios name and reads per-test entries out of the shared test-run
step's one JSON answer. The step is always driven as its DEPLOYED copy from the shared reference
layout, through ``_tq700g1_support.run_step``. Test bodies are written as strings so the fixtures are
real files on disk that pytest itself imports.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

CONTINUE_INI = "[pytest]\naddopts = --continue-on-collection-errors\n"

BROKEN_IMPORT_FILE = "import tq700e3_module_that_does_not_exist\n\n\ndef test_a():\n    assert True\n"
SETUP_ERROR_FILE = (
    "import pytest\n\n\n"
    "@pytest.fixture\n"
    "def broken_db():\n"
    "    raise RuntimeError('db down')\n\n\n"
    "def test_ok():\n    assert 1 + 1 == 2\n\n\n"
    "def test_setup(broken_db):\n    assert True\n"
)
TEARDOWN_ERROR_FILE = (
    "import pytest\n\n\n"
    "@pytest.fixture\n"
    "def messy():\n"
    "    yield 1\n"
    "    raise OSError('cleanup failed')\n\n\n"
    "def test_td(messy):\n    assert messy == 1\n"
)
FAILING_FILE = "def test_bad():\n    assert 1 == 2\n"
# A setup error followed by a test that outlives the budget: the run is cut short, so the step
# rebuilds its answer from the plugin's event stream rather than from the results file.
CUT_SHORT_FILE = SETUP_ERROR_FILE + "\n\ndef test_slow():\n    import time\n    time.sleep(30)\n"


def error_request(tmp_path: Path) -> list[str]:
    """The request of the scenario: tests/test_a.py cannot load, tests/test_b.py has a setup error."""
    root = S.make_project(
        tmp_path / "e3", {"test_a.py": BROKEN_IMPORT_FILE, "test_b.py": SETUP_ERROR_FILE},
        ini=CONTINUE_INI)
    return ["--test-root", str(root), "--paths", "tests/test_a.py", "tests/test_b.py"]


def teardown_request(tmp_path: Path) -> list[str]:
    root = S.make_project(tmp_path / "td", {"test_td.py": TEARDOWN_ERROR_FILE}, ini=CONTINUE_INI)
    return S.path_request(root, "tests/test_td.py")


def cut_short_request(tmp_path: Path) -> list[str]:
    """test_ok passes, test_setup errors in setup, test_slow runs past a 5-second budget."""
    root = S.make_project(tmp_path / "cs", {"test_cs.py": CUT_SHORT_FILE}, ini=CONTINUE_INI)
    return S.path_request(root, "tests/test_cs.py", "--budget-seconds", "5")


def assert_setup_error_kept_when_cut_short(layout: Path, tmp_path: Path) -> None:
    """On a run cut short after a setup error, the erroring test is still error / not-run."""
    answer, _ = answer_of(layout, cut_short_request(tmp_path))
    assert answer["outcome"] == "incomplete", answer
    setup = one_entry(answer, "::test_setup")
    assert (setup["outcome"], setup["kind"]) == ("error", "not-run"), answer
    assert one_entry(answer, "::test_ok")["outcome"] == "passed", answer


def answer_of(layout: Path, args: list[str]) -> tuple[dict, int]:
    proc = S.run_step(layout, args)
    return S.one_object(proc), proc.returncode


def entries(answer: dict, nodeid_end: str) -> list[dict]:
    """Every per-test entry whose node id ends with *nodeid_end*."""
    return [t for t in answer["tests"] if t["nodeid"].endswith(nodeid_end)]


def one_entry(answer: dict, nodeid_end: str) -> dict:
    found = entries(answer, nodeid_end)
    assert len(found) == 1, (nodeid_end, answer)
    return found[0]
