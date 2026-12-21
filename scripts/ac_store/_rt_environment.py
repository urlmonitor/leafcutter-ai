"""
MODULE: scripts/ac_store/_rt_environment.py
GOAL: Decide, for the shared test-run step, which interpreter runs the tests and
    which directory they run in, and carry every resolution warning into the
    answer (TQ-700d-1, TQ-700d-1-i, TQ-700d-1-ii).
BUSINESS CONTEXT: A verdict is only comparable when it says which tools produced
    it. Tests must run under the workspace's own interpreter and anchored at the
    project's test rootdir, whatever launched the step or where it started; a
    fallback (uv-managed workspace without uv) must be visible in the answer.
ARCHITECTURE: Reuses ``project_python.resolve_for_files`` (order configured,
    .venv, uv, current) and ``_done_proof_phase_helpers._resolve_pytest_run_cwd``
    (rootdir anchoring) by import; neither order is repeated here. Warnings that
    ``project_python`` logs during resolution are captured and returned.
    Registered in AC_STORE_DEPLOY_MAP (scripts/build_phases_ac_store.py).
"""

from __future__ import annotations

import logging
import os
import platform
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from _done_proof_phase_helpers import _resolve_pytest_run_cwd  # noqa: E402
from project_python import ProjectPython, resolve_for_files  # noqa: E402

logger = logging.getLogger("run_tests")


class _Collector(logging.Handler):
    """Collects the formatted WARNING+ messages of one logger."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Remember the record's message."""
        self.messages.append(record.getMessage())


def resolve_interpreter(test_root: Path) -> tuple[ProjectPython, list[str]]:
    """The project interpreter for *test_root* and the warnings raised while resolving it."""
    collector = _Collector()
    source_logger = logging.getLogger("project_python")
    source_logger.addHandler(collector)
    try:
        judge = resolve_for_files([test_root])
    finally:
        source_logger.removeHandler(collector)
    return judge, collector.messages


def version_of(argv: tuple[str, ...]) -> str | None:
    """Python version the interpreter command *argv* reports about itself (None if unaskable)."""
    if argv == (sys.executable,):
        return platform.python_version()
    try:
        proc = subprocess.run([*argv, "-c", "import platform;print(platform.python_version())"],
                              capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("cannot read the version of %s: %s", argv, exc)
        return None
    return proc.stdout.strip() or None


def _file_part(test_root: Path, selected: list[str]) -> list[Path]:
    """Absolute test files (or directories, as a pseudo file inside) named by *selected*."""
    files = []
    for item in selected:
        target = (test_root / item.split("::")[0]).resolve()
        files.append(target / "_" if target.is_dir() else target)
    return files


def anchor(test_root: Path, selected: list[str]) -> tuple[Path, list[str]]:
    """The directory pytest runs in and *selected* rewritten relative to it.

    With nothing selected the run stays at *test_root*. Otherwise the working directory is the
    nearest pytest rootdir at or above the selected files (done_proof's anchoring), or their
    common directory when there is none, never a distant ancestor.
    """
    root = test_root.resolve()
    if not selected:
        return root, []
    cwd = _resolve_pytest_run_cwd(_file_part(root, selected))
    if cwd is None:
        return root, list(selected)
    anchored = Path(cwd)
    return anchored, [os.path.relpath(root / item.split("::")[0], anchored)
                      + ("::" + item.split("::", 1)[1] if "::" in item else "")
                      for item in selected]
