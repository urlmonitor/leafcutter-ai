"""
MODULE: unit_tests/gates_give_a_verdict/_store_support.py
GOAL: A real pytest child running the real AC enforcement plugin over a synthetic AC
    store (written with yaml.safe_dump), which reports each test's outcome and every
    store file the process opened.
ARCHITECTURE: Not a test file. The open files are read from Python's audit events
    (conftest of the child), so the count holds however a record is read or parsed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]

_CONFTEST = '''\
import json, os, sys

STORE = os.path.realpath(os.environ["LEAFCUTTER_AC_STORE_ROOT"])
OPENED = []


def _note(event, args):
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        path = os.path.realpath(os.fsdecode(args[0]))
        if path.startswith(STORE + os.sep):
            OPENED.append(os.path.relpath(path, STORE).replace(os.sep, "/"))


sys.addaudithook(_note)


def pytest_sessionfinish(session):
    seen = sorted(set(OPENED))
    with open(os.environ["OPENED_REPORT"], "w", encoding="utf-8") as fh:
        json.dump(seen, fh)
'''


@dataclass
class PluginRun:
    outcomes: dict[str, str]  # test name -> passed | failed | xfail | skipped
    opened: list[str]  # store files opened, relative to the store
    output: str


def write_record(store: Path, rel: str, ac_id: str, work_status: str | None = "todo", **more) -> None:
    """Write one record at *rel*; ``work_status="(none)"`` leaves the key out."""
    data = {"id": ac_id, "title": "synthetic record", **more}
    if work_status != "(none)":
        data["work_status"] = work_status
    write_raw(store, rel, yaml.safe_dump(data, sort_keys=False))


def write_raw(store: Path, rel: str, text: str) -> None:
    path = store / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def failing_test(name: str, ac_id: str, marker: str = "") -> str:
    """Source of one failing test tagged with *ac_id*, optionally under a pytest marker."""
    decorator = f"@pytest.mark.{marker}\n" if marker else ""
    return f"{decorator}def {name}():\n    # covers: {ac_id}\n    assert False\n\n\n"


def run_plugin(root: Path, store: Path, tests: list[str], *, strict: str = "") -> PluginRun:
    """Run *tests* (test function sources) in a real pytest child with the plugin loaded."""
    project = root / "project"
    project.mkdir(parents=True, exist_ok=True)
    (project / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (project / "conftest.py").write_text(_CONFTEST, encoding="utf-8")
    (project / "test_tagged.py").write_text("import pytest\n\n\n" + "".join(tests), encoding="utf-8")
    report, junit = root / "opened.json", root / "junit.xml"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AC_ENFORCE", "PYTEST_"))}
    env.update(LEAFCUTTER_AC_STORE_ROOT=str(store), OPENED_REPORT=str(report), PYTHONPATH=str(REPO_ROOT),
               PYTHONDONTWRITEBYTECODE="1", AC_ENFORCE_STRICT=strict)
    env.pop("LEAFCUTTER_AC_ENFORCEMENT_MODE", None)
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "scripts.ac_store.pytest_ac_enforcement", "-p", "no:cacheprovider",
         f"--junitxml={junit}", "test_tagged.py"],
        cwd=project, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
    )
    output = proc.stdout + proc.stderr
    assert report.is_file() and junit.is_file(), output
    outcomes: dict[str, str] = {}
    for case in ET.parse(junit).getroot().iter("testcase"):
        skipped = case.find("skipped")
        if case.find("failure") is not None:
            outcomes[case.get("name", "")] = "failed"
        elif skipped is not None:
            outcomes[case.get("name", "")] = "xfail" if skipped.get("type") == "pytest.xfail" else "skipped"
        else:
            outcomes[case.get("name", "")] = "passed"
    return PluginRun(outcomes, json.loads(report.read_text(encoding="utf-8")), output)
