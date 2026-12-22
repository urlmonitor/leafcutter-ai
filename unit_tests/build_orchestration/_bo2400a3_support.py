"""
MODULE: unit_tests/build_orchestration/_bo2400a3_support.py
GOAL: Fixture helper shared by test_bo2400a_3_amended_red_baseline.py -- writes
      the one-function, covers-tagged test file those tests plant into a git
      worktree, so each test names only what differs (function name, AC id,
      body) instead of spelling out the file text.
"""

from __future__ import annotations

from pathlib import Path

from unit_tests.build_orchestration._fast_lane_test_support import _write


def write_covering_test(
    test_root: Path,
    func_name: str,
    ac_id: str,
    body: str = 'assert False, "not yet implemented"',
) -> None:
    """Write ``<test_root>/<func_name>.py`` holding one test tagged ``# covers: <ac_id>``.

    The file text is exactly what the tests used to spell out inline:
    ``def <func_name>():``, the covers comment, then *body*, all four-space indented.

    Args:
        test_root: Directory the file is written into (created when missing).
        func_name: Name of the test function; also the file's stem.
        ac_id: AC id placed in the ``# covers:`` tag.
        body: The single statement forming the function body.
    """
    _write(test_root / f"{func_name}.py", f"def {func_name}():\n    # covers: {ac_id}\n    {body}\n")
