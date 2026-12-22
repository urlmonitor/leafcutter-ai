"""Shared support for the TQ-700d-2 tests: a project whose package its interpreter cannot load.

Every test drives the DEPLOYED ``run_tests.py`` of the shared reference layout as a subprocess,
through the helpers of TQ-700d-1. Nothing here imports the step.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import _tq700d1_support as D
import _tq700g1_support as S

PACKAGE = "fxpkg"
IMPORTING_TEST = f"import {PACKAGE}\n\n\ndef test_uses_package():\n    assert {PACKAGE} is not None\n"
FAILING_AFTER_IMPORT = f"import {PACKAGE}\n\n\ndef test_really_fails():\n    assert 1 == 2\n"
TEST_REL = "tests/test_needs_pkg.py"
SRC_LAYOUT_INI = "[pytest]\npythonpath = src\n"


def make_project_with_package(root: Path, test_body: str = IMPORTING_TEST, *,
                              importable: bool = False) -> Path:
    """A workspace with ``src/fxpkg`` and one test importing it.

    With ``importable`` false the package sits in a src layout that nothing puts on the path, so
    the workspace interpreter cannot import it; with it true, pytest.ini adds ``src`` to the path.
    """
    S.make_project(root, {"test_needs_pkg.py": test_body},
                   ini=SRC_LAYOUT_INI if importable else "[pytest]\n")
    (root / ".git").mkdir(exist_ok=True)
    package = root / "src" / PACKAGE
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    return root.resolve()


def make_venv_without_pytest(root: Path) -> Path:
    """``root/.venv`` made WITHOUT system site packages: it cannot import pytest."""
    venv = root / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)],
                   check=True, capture_output=True)
    return venv / "bin" / "python"


def refusal_answer(layout: Path, root: Path) -> tuple[dict, subprocess.CompletedProcess]:
    """Run the deployed step on the project's test and return (answer, process)."""
    proc = D.run(layout, S.path_request(root, TEST_REL))
    return S.one_object(proc), proc


def without_tests(answer: dict) -> str:
    """The answer serialized without its per-test list (names there must not count)."""
    return json.dumps({k: v for k, v in answer.items() if k != "tests"})


def reported_outcomes(answer: dict) -> list[str]:
    """Per-test outcomes of the answer."""
    return [t["outcome"] for t in answer.get("tests", [])]
