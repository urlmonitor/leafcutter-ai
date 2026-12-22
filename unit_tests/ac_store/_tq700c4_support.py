"""Shared support for the TQ-700c-4 tests: a throwaway project whose known-failing list names
tests/test_fx.py::test_known, run through the DEPLOYED test-run step (shared reference layout).

The allowlist is written with the real serializer (yaml.safe_dump) in the field names the
project's own known-failing list reader (scripts/ac_store/known_failing_tests.py) reads.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

KNOWN_ID = "tests/test_fx.py::test_known"
EXPIRY = "2027-01-31"
REFERENCE = "TICKET-FX-1"
KNOWN_MESSAGE = "known-boom-verbatim-message"

KNOWN_FAILING_FILE = (
    "def test_known():\n"
    f"    assert 1 == 2, {KNOWN_MESSAGE!r}\n"
)
OK_FILE = "def test_ok():\n    assert 1 + 1 == 2\n"
NEW_FAILING_FILE = "def test_new():\n    assert 2 == 3, 'new-unlisted-boom'\n"
# An expected failure that is NOT on the list: it must stay xfailed, never known_failing.
MARKED_XFAIL_FILE = (
    "import pytest\n\n\n"
    "@pytest.mark.xfail(reason='marked, not listed')\n"
    "def test_marked():\n"
    "    assert 4 == 5\n"
)


def make_project(root: Path, *, listed: bool = True, with_new: bool = False,
                 with_marked: bool = False) -> Path:
    """Project with test_known (failing), test_ok (passing), optionally test_new (failing) and
    test_marked (an xfail-marked failure that is not on the list)."""
    ini = "[pytest]\npythonpath = .\naddopts = -p scripts.ac_store.known_failing_tests\n"
    files = {"test_fx.py": KNOWN_FAILING_FILE, "test_ok.py": OK_FILE}
    if with_new:
        files["test_new.py"] = NEW_FAILING_FILE
    if with_marked:
        files["test_marked.py"] = MARKED_XFAIL_FILE
    project = S.make_project(root, files, ini=ini)
    plugin_dir = project / "scripts" / "ac_store"
    plugin_dir.mkdir(parents=True)
    (project / "scripts" / "__init__.py").write_text("", encoding="utf-8")
    (plugin_dir / "__init__.py").write_text("", encoding="utf-8")
    shutil.copy(S.PLUGIN_SRC, plugin_dir / "known_failing_tests.py")
    config = project / "config"
    config.mkdir()
    entries = [{"test": KNOWN_ID, "ticket_ref": REFERENCE, "expiry": EXPIRY}] if listed else []
    (config / "known_failing_tests.yaml").write_text(
        yaml.safe_dump({"entries": entries}), encoding="utf-8")
    return project


def run(layout: Path, project: Path) -> tuple[dict, int]:
    """Run the deployed step over the whole tests/ directory; return (answer, exit status)."""
    proc = S.run_step(layout, S.path_request(project, "tests"))
    return S.one_object(proc), proc.returncode


def by_name(answer: dict) -> dict:
    """Map function name -> per-test entry."""
    return {t["function"]: t for t in answer["tests"]}


def reference_of(entry: dict):
    """The list entry's reference as the answer carries it (ticket_ref or reference)."""
    return entry.get("ticket_ref", entry.get("reference"))
