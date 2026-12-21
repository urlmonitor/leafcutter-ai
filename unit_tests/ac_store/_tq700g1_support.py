"""Shared support for the TQ-700e-1 / TQ-700g-1 tests of the shared test-run step.

The step under test is ``scripts/ac_store/run_tests.py`` and it does not exist yet. These tests pin
the command line the coder must build; every option below is part of that contract:

    run_tests.py --test-root DIR [--ac-root DIR] [--ac-ids ID ...] [--paths PATH ...]
                 [--budget-seconds N]

* no ``--ac-ids`` and no ``--paths``  -> the full suite under ``--test-root``
* ``--ac-ids``                        -> the tests linked to those AC ids under ``--ac-root``
* ``--paths``                         -> those files or node ids, relative to ``--test-root``

Every test drives the DEPLOYED copy of the step from the shared reference layout (TQ-600a) as a
subprocess, never an import of the source module.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
import yaml

STEP_REL = Path(".leafcutter") / "scripts" / "ac_store" / "run_tests.py"
REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_SRC = REPO_ROOT / "scripts" / "ac_store" / "known_failing_tests.py"

OUTCOMES = {"passed", "failed", "error", "incomplete"}
EXIT_STATUS = {"passed": 0, "failed": 1, "error": 2, "incomplete": 3}

RUN_FIELDS = (
    "run_id", "scope", "collected", "strict", "interpreter", "interpreter_source", "layout",
    "prepared_copy", "code_root", "rootdir", "commit", "commit_dirty", "command", "budget_seconds",
    "duration_seconds", "exit_code", "outcome", "reason", "warnings",
)

PASSING = "def test_ok():\n    assert 1 + 1 == 2\n"
FAILING = "def test_bad():\n    assert 1 == 2\n"
NO_TESTS = "VALUE = 1\n"
SLOW = "import time\n\n\ndef test_slow():\n    time.sleep(120)\n"
NOISY = textwrap.dedent('''\
    import warnings

    warnings.warn("COLLECTION-DEPRECATION-MARKER", DeprecationWarning)


    def test_noisy():
        print('{"outcome": "passed"')
        print("}")
        warnings.warn("RUNTIME-DEPRECATION-MARKER", DeprecationWarning)
        assert False, "noisy failure"
''')

# The deployed step is started with this as PYTHONPATH to provoke an internal fault: every
# subprocess launch raises, which is an unexpected exception before any test session exists.
FAULT_SITECUSTOMIZE = textwrap.dedent('''\
    import subprocess

    def _boom(*args, **kwargs):
        raise RuntimeError("injected internal fault")

    subprocess.Popen.__init__ = _boom
''')


def step_script(layout: Path) -> Path:
    """Return the deployed step; fail the test with a plain message when it is absent."""
    script = Path(layout) / STEP_REL
    assert script.is_file(), f"deployed step is missing: {script}"
    return script


def make_project(root: Path, files: dict[str, str], *, ini: str = "[pytest]\n") -> Path:
    """Write a throwaway project: pytest.ini plus ``tests/<name>`` files. Returns the root."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "pytest.ini").write_text(ini, encoding="utf-8")
    tests = root / "tests"
    tests.mkdir(exist_ok=True)
    for name, body in files.items():
        (tests / name).write_text(body, encoding="utf-8")
    return root


def make_ac_store(root: Path, ac_id: str) -> Path:
    """Write one AC record with the real serializer; it links no test. Returns the store dir."""
    store = root / "acs"
    store.mkdir(parents=True, exist_ok=True)
    record = {"id": ac_id, "status": "active", "work_status": "todo", "covered_by": []}
    (store / f"{ac_id}.yaml").write_text(yaml.safe_dump(record), encoding="utf-8")
    return store


def command(layout: Path, args: list[str]) -> list[str]:
    return [sys.executable, str(step_script(layout)), *args]


def run_step(layout: Path, args: list[str], *, env_extra: dict[str, str] | None = None,
             timeout: int = 180) -> subprocess.CompletedProcess:
    """Run the deployed step as a command and return the finished process."""
    import os

    env = dict(os.environ)
    env.update(env_extra or {})
    return subprocess.run(
        command(layout, args), capture_output=True, text=True, timeout=timeout, env=env,
        check=False,
    )


def one_object(proc: subprocess.CompletedProcess) -> dict:
    """Parse stdout as exactly one JSON object; fail with the raw streams when it is not."""
    text = proc.stdout
    assert text.strip(), f"stdout is empty; stderr was:\n{proc.stderr}"
    try:
        answer = json.loads(text)
    except json.JSONDecodeError as exc:
        pytest.fail(f"stdout is not one JSON object ({exc}):\n{text}")
    assert isinstance(answer, dict), f"stdout is not an object: {type(answer)}"
    return answer


def path_request(root: Path, rel: str, *extra: str) -> list[str]:
    return ["--test-root", str(root), "--paths", rel, *extra]


def request_for(kind: str, tmp_path: Path) -> tuple[list[str], str]:
    """Build one of the named request kinds; return (args, expected outcome).

    passed / failed / error (empty selection) / incomplete (budget 3 s against a sleeping test).
    """
    if kind == "passed":
        root = make_project(tmp_path / "p", {"test_ok.py": PASSING})
        return path_request(root, "tests/test_ok.py"), "passed"
    if kind == "failed":
        root = make_project(tmp_path / "f", {"test_bad.py": FAILING})
        return path_request(root, "tests/test_bad.py"), "failed"
    if kind == "error":
        root = make_project(tmp_path / "e", {"test_empty.py": NO_TESTS})
        return path_request(root, "tests/test_empty.py"), "error"
    if kind == "incomplete":
        root = make_project(tmp_path / "i", {"test_slow.py": SLOW})
        return path_request(root, "tests/test_slow.py", "--budget-seconds", "3"), "incomplete"
    raise ValueError(kind)


def internal_fault_env(tmp_path: Path) -> dict[str, str]:
    """Environment that makes every subprocess launch inside the step raise."""
    fault_dir = tmp_path / "fault"
    fault_dir.mkdir(exist_ok=True)
    (fault_dir / "sitecustomize.py").write_text(FAULT_SITECUSTOMIZE, encoding="utf-8")
    return {"PYTHONPATH": str(fault_dir)}
