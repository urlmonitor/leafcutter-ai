"""Shared support for the TQ-700d-4 tests: a run pointed at a deliberately altered copy.

Contract the tests pin for the step (``run_tests.py``) that the coder must build:

* ``--code-root DIR`` names the code to check. ``DIR`` is laid out like a prepared copy: it holds a
  ``scripts/`` directory, and the tests import their code from there ONLY, ahead of the workspace's
  own source and prepared copy. The answer's ``code_root`` is ``DIR`` (resolved, absolute).
* the workspace is read, never written; no staleness check (TQ-700d-3) applies to ``DIR``.

The workspace is made by hand (a source tree, a prepared copy of identical content, a tests project
whose ``pytest.ini`` puts the workspace's OWN prepared copy on the import path), so no test spawns
a build. Every run is the DEPLOYED ``run_tests.py`` of the shared reference layout, as a command.
Nothing here imports the step.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import _tq700g1_support as S

FX_GOOD = "def value():\n    return 1\n"
FX_ALTERED = "def value():\n    return 0\n"
TEST_VALUE = (
    "import fx_mod\n\n\n"
    "def test_value():\n"
    "    assert fx_mod.value() == 1\n"
)
TEST_REL = "fxtests/test_fx.py"
CODE_ROOT_FLAG = "--code-root"


def make_workspace(root: Path) -> Path:
    """A workspace whose source and prepared copy both say ``value() == 1``."""
    for rel in ("leafcutter-ai/templates/scripts", ".leafcutter/scripts"):
        (root / rel).mkdir(parents=True, exist_ok=True)
        (root / rel / "fx_mod.py").write_text(FX_GOOD, encoding="utf-8")
    tests = root / "fxtests"
    tests.mkdir(exist_ok=True)
    (tests / "pytest.ini").write_text("[pytest]\npythonpath = ../.leafcutter/scripts\n",
                                      encoding="utf-8")
    (tests / "test_fx.py").write_text(TEST_VALUE, encoding="utf-8")
    (root / ".git").mkdir(exist_ok=True)
    return root.resolve()


def make_altered_copy(parent: Path) -> Path:
    """The wrong-version copy: outside the workspace, ``fx_mod.value()`` returns 0."""
    copy = parent / "wv-1"
    (copy / "scripts").mkdir(parents=True)
    (copy / "scripts" / "fx_mod.py").write_text(FX_ALTERED, encoding="utf-8")
    return copy.resolve()


def make_bare_project(root: Path) -> Path:
    """A project with no prepared copy at all: its test can only import fx_mod from the code root."""
    S.make_project(root, {"test_fx.py": TEST_VALUE})
    (root / ".git").mkdir(exist_ok=True)
    return root.resolve()


def request(root: Path, rel: str, copy: Path) -> list[str]:
    return S.path_request(root, rel, CODE_ROOT_FLAG, str(copy))


def snapshot(root: Path) -> dict[str, str]:
    """Hash of every file under *root* (cache directories excluded), keyed by relative path."""
    out: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or {"__pycache__", ".pytest_cache"} & set(path.parts):
            continue
        out[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def copy_of(root: Path, target: Path) -> Path:
    shutil.copytree(root, target)
    return target
