"""Shared fixture workspace for the TQ-700a-2 tests of the shared test-run step.

The workspace is the one the criterion names: two tests linked to FX-100a-1 that pass, and an
unrelated test ``tests/test_other.py::test_unrelated`` linked to nothing that fails. Every AC record is
written with ``yaml.safe_dump``; the step is the DEPLOYED copy, run as a subprocess.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import _tq700a1_support as W

AC_ID = W.AC_ID
UNRELATED = "tests/test_other.py::test_unrelated"
LINKED = (f"{W.FX_FILE}::test_one", f"{W.FX_FILE}::test_two")

_FX_SOURCE = textwrap.dedent(f'''\
    def test_one():
        # covers: {AC_ID}
        assert 1 == 1


    def test_two():
        # covers: {AC_ID}
        assert 2 == 2
    ''')
_OTHER_SOURCE = textwrap.dedent('''\
    def test_unrelated():
        assert 1 == 2, "UNRELATED-FAILURE-MARKER"
    ''')


def workspace(tmp_path: Path, *, other_source: str = _OTHER_SOURCE) -> tuple[Path, Path]:
    """Return ``(test_root, ac_store)`` for the scoped-versus-full scenario."""
    root = W.S.make_project(tmp_path / "proj", {"test_fx.py": _FX_SOURCE, "test_other.py": other_source})
    return root, W.write_ac_store(tmp_path)


def scoped_answer(layout: Path, root: Path, store: Path) -> dict:
    """The deployed step's answer to the AC-id request."""
    return W.answer_of(layout, W.ac_request(root, store))


def full_answer(layout: Path, root: Path, store: Path) -> dict:
    """The deployed step's answer to the full-suite request."""
    return W.answer_of(layout, W.full_request(root, store))
