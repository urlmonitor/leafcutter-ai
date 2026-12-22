"""Shared support for the TQ-700c-2 tests of the shared test-run step.

Every test drives the DEPLOYED ``run_tests.py`` (shared reference layout) as a subprocess over a
five-test fixture project: one test of each outcome pytest can report for expected failures,
unexpected passes and skips. The answer is expected to carry a ``counts`` object keyed by outcome.
"""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

FIVE_TESTS = textwrap.dedent('''\
    import pytest


    @pytest.mark.xfail(reason="not built yet")
    def test_t_xf():
        assert 1 == 2


    @pytest.mark.xfail(reason="flaky upstream", strict=False)
    def test_t_xp():
        assert 1 == 1


    @pytest.mark.xfail(reason="must still fail", strict=True)
    def test_t_xs():
        assert 1 == 1


    @pytest.mark.skip(reason="needs db")
    def test_t_sk():
        assert 1 == 2


    def test_t_ok():
        assert 1 == 1
''')

EXPECTED = {
    "test_t_xf": "xfailed",
    "test_t_xp": "xpassed",
    "test_t_xs": "failed",
    "test_t_sk": "skipped",
    "test_t_ok": "passed",
}


def run_five(layout: Path, tmp_path: Path) -> dict:
    """Run the deployed step over the five-test fixture and return its one JSON answer."""
    root = S.make_project(tmp_path / "project", {"test_five.py": FIVE_TESTS})
    return S.one_object(S.run_step(layout, S.path_request(root, "tests/test_five.py")))


def by_function(answer: dict) -> dict[str, dict]:
    """The answer's per-test entries keyed by test function name."""
    return {t["function"]: t for t in answer["tests"]}
