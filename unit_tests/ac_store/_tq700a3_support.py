"""Shared fixture workspaces for the TQ-700a-3 / TQ-700a-3-i tests of the shared test-run step.

Contract pinned (TQ-700a-3 ``delivers_to``): for every requested nodeid exactly one per-test entry in
``answer["tests"]``, shaped ``{nodeid, outcome, kind, reason, message}``. A requested id no file defines
is ``outcome: not-run, kind: not-run, reason: not_collected``; a requested id inside a file that fails to
import is ``outcome: error, kind: not-run, reason: collection_error`` with the file's verbatim error
line in ``message``. The run outcome is ``error`` / ``requested_test_not_collected`` when any requested
id was not collected. The step is always the DEPLOYED copy, run as a subprocess.
"""

from __future__ import annotations

from pathlib import Path

import _tq700g1_support as S

ONE = "tests/test_fx.py::test_one"
GONE = "tests/test_fx.py::test_gone"
BROKEN_A = "tests/test_broken.py::test_a"
VERBATIM = "ModuleNotFoundError: No module named 'mypkg.missing'"

_FX = "def test_one():\n    assert 1 == 1\n"
_BROKEN = "import mypkg.missing\n\n\ndef test_a():\n    assert True\n"


def present_and_missing_request(tmp_path: Path) -> list[str]:
    """Request naming test_one (passes) and test_gone (no file defines it)."""
    root = S.make_project(tmp_path / "proj", {"test_fx.py": _FX})
    return ["--test-root", str(root), "--paths", ONE, GONE]


def broken_and_missing_request(tmp_path: Path) -> list[str]:
    """Request naming test_a (file will not import) and test_gone (no file defines it)."""
    root = S.make_project(tmp_path / "proj", {"test_fx.py": _FX, "test_broken.py": _BROKEN})
    # A real package mypkg without a submodule missing, so Python's own error names mypkg.missing
    # (without the package it would name only mypkg). pytest puts tests/ on sys.path.
    (root / "tests" / "mypkg").mkdir()
    (root / "tests" / "mypkg" / "__init__.py").write_text("", encoding="utf-8")
    return ["--test-root", str(root), "--paths", BROKEN_A, GONE]


TWO = "tests/test_fx.py::test_two"


def directory_and_nodeid_request(tmp_path: Path) -> list[str]:
    """Request naming the tests/ directory whole and test_one inside it; test_fx.py also holds test_two."""
    root = S.make_project(tmp_path / "proj", {"test_fx.py": _FX + "\n\ndef test_two():\n    assert 2 == 2\n"})
    return ["--test-root", str(root), "--paths", "tests", ONE]


def broken_file_request(tmp_path: Path) -> list[str]:
    """Request naming the broken FILE, not a node id: nothing requested is missing, so the load error decides the run."""
    args = broken_and_missing_request(tmp_path)
    return [*args[:-2], BROKEN_A.split("::")[0]]


def answer_of(layout: Path, args: list[str]) -> dict:
    return S.one_object(S.run_step(layout, args))


def entries_for(answer: dict, nodeid: str) -> list[dict]:
    """Every per-test entry whose nodeid is exactly *nodeid*."""
    return [t for t in answer["tests"] if t["nodeid"] == nodeid]


def only_entry(answer: dict, nodeid: str) -> dict:
    found = entries_for(answer, nodeid)
    assert len(found) == 1, (nodeid, answer["tests"])
    return found[0]
