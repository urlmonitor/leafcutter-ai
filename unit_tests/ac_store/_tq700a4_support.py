"""Shared fixture workspace for the TQ-700a-4 tests: the step keeps the suite's own settings.

The throwaway suite's own ``pytest.ini`` runs tests across two xdist workers (``-n 2``) and deselects
tests marked manual by default (``-m "not manual"``). Its fixture test writes the name of the worker
process it ran in (``PYTEST_XDIST_WORKER``, e.g. ``gw0``; empty in a single process) to a record
file; its manual test writes a sentinel file only if it runs. The step is the DEPLOYED copy, run as a
subprocess from the shared reference layout.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import _tq700g1_support as S

AC_ID = "ZZ-70041a-1"
WORKER_FILE = "worker_name.txt"
SENTINEL_FILE = "manual_ran.txt"

INI = textwrap.dedent('''\
    [pytest]
    addopts = -n 2 -m "not manual"
    markers =
        manual: deselected by default
''')


def _worker_test(root: Path) -> str:
    return textwrap.dedent(f'''\
        import os
        from pathlib import Path


        def test_reports_worker():
            # covers: {AC_ID}
            Path({str(root / WORKER_FILE)!r}).write_text(
                os.environ.get("PYTEST_XDIST_WORKER", ""), encoding="utf-8")


        import pytest


        @pytest.mark.manual
        def test_manual_sentinel():
            Path({str(root / SENTINEL_FILE)!r}).write_text("ran", encoding="utf-8")
    ''')


def make_suite(root: Path) -> Path:
    """A suite whose own settings are parallel + manual-deselecting. Returns the root."""
    S.make_project(root, {}, ini=INI)
    (root / "tests" / "test_worker.py").write_text(_worker_test(root), encoding="utf-8")
    return root


def reset(root: Path) -> None:
    """Remove the record files so each request is observed on its own."""
    for name in (WORKER_FILE, SENTINEL_FILE):
        (root / name).unlink(missing_ok=True)


def worker_name(root: Path) -> str | None:
    path = root / WORKER_FILE
    return path.read_text(encoding="utf-8") if path.is_file() else None


def manual_ran(root: Path) -> bool:
    return (root / SENTINEL_FILE).exists()


def full_args(root: Path) -> list[str]:
    return ["--test-root", str(root)]


def path_args(root: Path) -> list[str]:
    return ["--test-root", str(root), "--paths", "tests/test_worker.py"]


def requests(root: Path) -> dict[str, list[str]]:
    return {"full": full_args(root), "paths": path_args(root)}


def step_added_override(command: list[str]) -> list[str]:
    """Tokens of *command* that change the worker count or the default deselection."""
    bad = []
    start = command.index("pytest") + 1 if "pytest" in command else 0  # skip "python -m"
    command = command[start:]
    for i, tok in enumerate(command):
        nxt = command[i + 1] if i + 1 < len(command) else ""
        if tok in ("-n", "--numprocesses", "-m", "--deselect", "--dist", "-d", "--maxprocesses"):
            bad.append(tok)
        elif tok.startswith(("-n", "--numprocesses=", "--deselect=", "-m=")) and tok != "-n" and (
                tok[2:].isdigit() or tok.startswith(("--numprocesses=", "--deselect=", "-m="))):
            bad.append(tok)
        elif tok == "-p" and "xdist" in nxt:
            bad.append(f"-p {nxt}")
        elif tok.startswith("-m") and tok != "-m" and not tok.startswith("-mi"):
            bad.append(tok)
    return bad
