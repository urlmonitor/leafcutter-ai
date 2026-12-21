"""
MODULE: unit_tests/build_orchestration/test_tq500g3v_rmtree_on_python311.py
GOAL: The sweep check's base-export cleanup (``_cs_runs._rmtree``) works on
    Python 3.11, where ``shutil.rmtree`` has ``onerror`` and no ``onexc``.

AC: docs/acceptance-criteria/testing-quality/TQ-500-checks-that-can-fail/TQ-500g-3-v.yaml

HOW 3.11 IS REPRODUCED: ``shutil.rmtree`` inside ``_cs_runs`` is replaced by a
function with Python 3.11's exact parameter list (``path, ignore_errors=False,
onerror=None, *, dir_fd=None``) that forwards to the real one. A keyword 3.11
does not know raises TypeError there exactly as it does on a real 3.11.

BEFORE THE FIX: ``_rmtree`` passed ``onexc=``; the TypeError is not an OSError,
so it escaped ``_rmtree`` and crashed the sweep check on every 3.11 consumer.
"""

from __future__ import annotations

import importlib
import os
import shutil
import stat
import sys
from pathlib import Path

import unit_tests.build_orchestration._tq500g3i_fixtures as fx


def _runs():
    if str(fx.SCRIPTS) not in sys.path:
        sys.path.insert(0, str(fx.SCRIPTS))
    return importlib.import_module("_cs_runs")


def _tree(root: Path) -> Path:
    target = root / "export"
    (target / "pkg").mkdir(parents=True)
    locked = target / "pkg" / "locked.py"
    locked.write_text("x = 1\n", encoding="utf-8")
    locked.chmod(stat.S_IRUSR)
    return target


def test_rmtree_cleanup_uses_onerror_where_onexc_does_not_exist(tmp_path: Path, monkeypatch):
    # covers: TQ-500g-3-v
    # angle: criterion
    # must_catch: shutil.rmtree called with onexc=, a keyword Python 3.11 rejects with TypeError
    runs = _runs()
    real = shutil.rmtree
    seen: dict = {}

    def rmtree_311(path, ignore_errors=False, onerror=None, *, dir_fd=None):
        seen["onerror"] = onerror
        return real(path, ignore_errors=ignore_errors, onerror=onerror, dir_fd=dir_fd)

    monkeypatch.setattr(runs.shutil, "rmtree", rmtree_311)
    target = _tree(tmp_path)
    runs._rmtree(target)
    assert not target.exists(), "the base export must be removed on Python 3.11"
    assert callable(seen.get("onerror")), seen
    loose = tmp_path / "loose.py"  # the handler speaks 3.11's (func, path, exc_info) protocol
    loose.write_text("y = 2\n", encoding="utf-8")
    loose.chmod(stat.S_IRUSR)
    seen["onerror"](os.unlink, str(loose), (PermissionError, PermissionError("ro"), None))
    assert not loose.exists()


def test_rmtree_cleanup_still_uses_onexc_where_it_exists(tmp_path: Path, monkeypatch):
    # covers: TQ-500g-3-v
    # angle: boundary
    # must_catch: the deprecated onerror used everywhere, warning on every Python 3.12+ run
    runs = _runs()
    real = shutil.rmtree
    seen: dict = {}

    def rmtree_312(path, ignore_errors=False, onerror=None, *, onexc=None, dir_fd=None):
        seen.update(onerror=onerror, onexc=onexc)
        return real(path, ignore_errors=ignore_errors)

    monkeypatch.setattr(runs.shutil, "rmtree", rmtree_312)
    target = _tree(tmp_path)
    runs._rmtree(target)
    assert not target.exists()
    assert seen["onerror"] is None and callable(seen["onexc"]), seen
