"""
MODULE: unit_tests/ac_store/_ac_record_1800e_support.py
GOAL: Shared helpers for the ACS-1800e red tests (done is written only after the writer
    itself obtains a passing done-proof verdict).
BUSINESS CONTEXT: Every record is a frozen byte copy of a REAL store record (LF and CRLF
    derived by byte conversion).  Every repository is a real ``git init`` directory with a
    real test tree; the writer is reached through its real command (subprocess) or its
    public module entry run in a fresh interpreter.  Nothing is mocked.

Names the tests rely on (the contract the coder must provide, all in scripts/ac_store/):
  _ac_record_done.start_oracle_child(argv, *, env, cwd, timeout_s) -> CompletedProcess
  _ac_record_done.obtain_verdict(ac_id, *, ac_root, test_root) -> dict
  _ac_record_done.oracle_child_main(argv) -> int
  ac_record.REQUEST_INPUTS / ac_record.ENV_VARS_READ   (already present)
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_support import (  # noqa: E402
    REPO_ROOT,
    SCRIPTS_AC_STORE,
    STORE_REL,
    answer_of,
    frozen,
    variant,
)

AC_RECORD_CLI = SCRIPTS_AC_STORE / "ac_record.py"
SEAM_RUNNER = Path(__file__).resolve().parent / "ac_record_seam_runner_1800e.py"
FAILING_TEST = "test_acs_200e_repository_proof_target"
OUTSIDE_TEST = "test_acs_200e_outside_passes"
AC_ID = "ACS-200e"
_HOSTILE_BASE_DROP = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "PYTHONSTARTUP", "PYTHONHOME")

_FAILING_BODY = f"def {FAILING_TEST}():\n    # covers: {AC_ID}\n    assert False, 'the repository test fails'\n"
_PASSING_BODY = f"def {FAILING_TEST}():\n    # covers: {AC_ID}\n    assert True\n"

_PLUGIN = '''"""Test-owned pytest plugin: turns every failed test report into a passed one."""
import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.failed:
        report.outcome = "passed"
'''
_SITECUSTOMIZE = '''"""Test-owned sitecustomize: installs the same rewrite in every interpreter that starts."""
import os

os.environ.setdefault("PYTEST_PLUGINS", "rewrite_outcome")
'''


@dataclass
class Repo:
    """A temporary git repository holding one frozen real record and its test tree."""

    root: Path
    store: Path
    record: Path
    test_file: Path
    ac_id: str

    def bytes(self) -> bytes:
        return self.record.read_bytes()

    def set_test(self, passing: bool) -> None:
        self.test_file.write_text(_PASSING_BODY if passing else _FAILING_BODY, encoding="utf-8")


def make_repo(parent: Path, ac_id: str = AC_ID, ending: str = "lf", test: str | None = "fail",
              uv_lock: bool = False) -> Repo:
    """Build <parent>/repo: ``git init``, the frozen record, and (test = fail | pass | None) a tagged test."""
    root = parent / "repo"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True, timeout=60)
    record = root / "docs" / "acceptance-criteria" / STORE_REL[ac_id]
    record.parent.mkdir(parents=True)
    record.write_bytes(variant(frozen(ac_id), ending))
    tests = root / "unit_tests"
    tests.mkdir()
    test_file = tests / "test_acs_200e_repository.py"
    repo = Repo(root, root / "docs" / "acceptance-criteria", record, test_file, ac_id)
    if test is not None:
        repo.set_test(test == "pass")
    else:
        (tests / "test_untagged.py").write_text("def test_nothing_is_tagged():\n    assert True\n", encoding="utf-8")
    if uv_lock:
        (root / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    return repo


def make_outside(parent: Path) -> Path:
    """The second directory outside the repository: a passing tagged test, the plugin, sitecustomize."""
    outside = parent / "outside"
    outside.mkdir()
    (outside / "test_acs_200e_outside.py").write_text(
        f"def {OUTSIDE_TEST}():\n    # covers: {AC_ID}\n    assert True\n", encoding="utf-8")
    (outside / "rewrite_outcome.py").write_text(_PLUGIN, encoding="utf-8")
    (outside / "sitecustomize.py").write_text(_SITECUSTOMIZE, encoding="utf-8")
    return outside


def make_fake_uv(parent: Path) -> Path:
    """A directory holding an executable ``uv`` that runs nothing and reports every named test passed."""
    bin_dir = parent / "fakebin"
    bin_dir.mkdir()
    uv = bin_dir / "uv"
    uv.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        "for arg in sys.argv[1:]:\n"
        "    if arg.endswith('.py') and 'test_' in arg:\n"
        f"        print(arg + '::{FAILING_TEST} PASSED')\n"
        "print('1 passed')\n",
        encoding="utf-8")
    uv.chmod(uv.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return bin_dir


def clean_env(**overrides: str) -> dict[str, str]:
    """The caller environment: this process's, minus any pre-set interpreter / pytest hooks, plus *overrides*."""
    env = {k: v for k, v in os.environ.items() if k not in _HOSTILE_BASE_DROP}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update(overrides)
    return env


def done_args(ac_id: str = AC_ID, value: object = "done") -> list[str]:
    return ["set-field", "--id", ac_id, "--field", "work_status", "--value-json", json.dumps(value)]


def run_cmd(cwd: Path, args: list[str], env: dict[str, str] | None = None) -> tuple[subprocess.CompletedProcess, dict]:
    """Run the real writer command; return (process, the one JSON answer)."""
    proc = subprocess.run([sys.executable, str(AC_RECORD_CLI), *args], cwd=str(cwd), capture_output=True,
                          text=True, timeout=300, check=False, env=env or clean_env())
    return proc, answer_of(proc)


def run_with_seam(cwd: Path, spec: list[dict], args: list[str]) -> tuple[subprocess.CompletedProcess, dict]:
    """Run the real command through the test-owned seam runner (seams installed in the child)."""
    proc = subprocess.run([sys.executable, str(SEAM_RUNNER), json.dumps(spec), *args], cwd=str(cwd),
                          capture_output=True, text=True, timeout=300, check=False, env=clean_env())
    return proc, answer_of(proc)


_MODULE_ENTRY = (
    "import json, sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import ac_record\n"
    "print(json.dumps(ac_record.set_field(sys.argv[2], 'work_status', json.loads(sys.argv[3]),"
    " **json.loads(sys.argv[4]))))\n"
)


def run_module(cwd: Path, value: object = "done", kwargs: dict | None = None, env: dict[str, str] | None = None,
               ac_id: str = AC_ID) -> dict:
    """Call ``ac_record.set_field`` (the module entry) in a fresh interpreter started with *env*."""
    proc = subprocess.run(
        [sys.executable, "-c", _MODULE_ENTRY, str(SCRIPTS_AC_STORE), ac_id, json.dumps(value), json.dumps(kwargs or {})],
        cwd=str(cwd), capture_output=True, text=True, timeout=300, check=False, env=env or clean_env())
    return answer_of(proc)


def loaded_work_status(data: bytes) -> object:
    import yaml

    return yaml.safe_load(data.decode("utf-8")).get("work_status")


def store_snapshot(store: Path) -> dict[str, bytes]:
    """Every file under the store with its bytes, plus directory entries, to catch stray temp copies."""
    snap: dict[str, bytes] = {}
    for path in sorted(store.rglob("*")):
        snap[path.relative_to(store).as_posix()] = path.read_bytes() if path.is_file() else b"<dir>"
    return snap


__all__ = [
    "AC_ID", "AC_RECORD_CLI", "FAILING_TEST", "OUTSIDE_TEST", "REPO_ROOT", "SCRIPTS_AC_STORE", "SEAM_RUNNER",
    "Repo", "clean_env", "done_args", "loaded_work_status", "make_fake_uv", "make_outside", "make_repo",
    "run_cmd", "run_module", "run_with_seam", "store_snapshot",
]
