"""Shared support for the TQ-700e-4 family: a failing test's kind is read from the run.

Builds the throwaway project the scenario names: an importable package ``fxpkg`` with no submodule
``fxpkg.totals``, and one test file that itself imports cleanly. The step is always driven as its
DEPLOYED copy from the shared reference layout, through ``_tq700g1_support.run_step``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

INI = "[pytest]\npythonpath = .\n"
PKG_INIT = "def add(a, b):\n    return a + b\n"

KINDS_FILE = '''\
import pytest

import fxpkg


def test_assert_after_code_ran():
    assert fxpkg.add(0, 1) == 2


def test_asserts_the_new_total():
    """Checks that the new total is computed correctly."""
    from fxpkg.totals import total
    assert total([1, 2]) == 3


def test_attribute_lookup_before_code_ran():
    """Asserts the totals module exposes total."""
    assert fxpkg.totals.total([1]) == 1


def test_names_an_import_error_but_asserts():
    """Handles ModuleNotFoundError when the totals module is missing."""
    assert fxpkg.add(1, 1) == 3, "ModuleNotFoundError"


@pytest.mark.skip(reason="skipped on purpose")
def test_skipped():
    assert fxpkg.add(1, 1) == 2


def test_passes():
    assert fxpkg.add(1, 1) == 2
'''


def kinds_request(tmp_path: Path) -> list[str]:
    """Write the fxpkg project and return the step request for its one test file."""
    root = S.make_project(tmp_path / "k4", {"test_kinds.py": KINDS_FILE}, ini=INI)
    pkg = root / "fxpkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text(PKG_INIT, encoding="utf-8")
    return S.path_request(root, "tests/test_kinds.py")


def answer_of(layout: Path, args: list[str]) -> dict:
    return S.one_object(S.run_step(layout, args))


def one_entry(answer: dict, name: str) -> dict:
    found = [t for t in answer["tests"] if t["nodeid"].endswith("::" + name)]
    assert len(found) == 1, (name, answer)
    return found[0]
