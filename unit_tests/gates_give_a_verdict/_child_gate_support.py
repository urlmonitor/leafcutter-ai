"""
MODULE: unit_tests/gates_give_a_verdict/_child_gate_support.py
GOAL: Run each of the three build gates as the kernel does (a fresh interpreter with
    ``-X utf8``, no PYTHONUTF8 in the environment) over a real sandbox whose pytest
    child gets an extra conftest.
ARCHITECTURE: Not a test file. ``LC_ALL=C.UTF-8`` keeps a Linux child out of the
    UTF-8 mode that the C and POSIX locales switch on by themselves.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1x_fixtures as x

SCRIPTS = gitfx.REPO_ROOT / "scripts" / "build_orchestration"
AC_ID = "TQ-9101"
GATES = ("red_gate", "green_gate", "wrong_version_check")


def _gate_env() -> dict[str, str]:
    drop = ("PYTHONUTF8", "PYTHONIOENCODING", "PYTHONLEGACYWINDOWSSTDIO", "LEAFCUTTER_KERNEL_RUN_ROOT")
    env = {k: v for k, v in os.environ.items() if k not in drop and not k.startswith(("LC_", "PYTEST_"))}
    env.update(LC_ALL="C.UTF-8", LANG="C.UTF-8", PYTHONDONTWRITEBYTECODE="1")
    return env


def _run(args: list[str], cwd: Path) -> dict:
    proc = subprocess.run([sys.executable, "-X", "utf8", *args], cwd=cwd, env=_gate_env(), capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=420)
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        raise AssertionError(f"the gate printed no JSON (exit {proc.returncode}):\n{proc.stderr[-1800:]}") from None


def _plain_work(root: Path, conftest: str, expected: str) -> tuple[Path, Path]:
    work, _ = gitfx.make_worktree(root)
    gitfx.write(work / "unit_tests" / "conftest.py", conftest)
    gitfx.write(work / "unit_tests" / "test_one.py", f"def test_one():\n    # covers: {AC_ID}\n    assert {expected}\n")
    ac_root = root / "ac_store"
    gitfx.write_ac_yaml(ac_root, AC_ID, [{"name": "test_one"}])
    return work, ac_root


def red_gate(root: Path, conftest: str) -> None:
    """The red gate must answer "established": the one new test fails by assertion."""
    work, ac_root = _plain_work(root, conftest, "1 == 2")
    out = _run([str(SCRIPTS / "fast_lane.py"), "verify_red_baseline", "--ac-ids", AC_ID, "--test-root", str(work),
                "--ac-root", str(ac_root)], work)
    assert out.get("gate_passed", out.get("verified")) is True, out


def green_gate(root: Path, conftest: str) -> None:
    """The green gate must answer green: the one covering test passes."""
    work, ac_root = _plain_work(root, conftest, "1 == 1")
    out = _run([str(SCRIPTS / "fast_lane.py"), "verify_green_and_coverage", "--ac-ids", AC_ID, "--test-root",
                str(work), "--ac-root", str(ac_root)], work)
    assert out["green"] is True and out["failing_tests"] == [], out


def wrong_version_check(root: Path, conftest: str) -> None:
    """The wrong-version check must pass: every owed wrong version is caught."""
    sb = x.build(root)
    (sb.work / "conftest.py").write_text(conftest, encoding="utf-8")
    out = _run([str(SCRIPTS / "wrong_version_runner.py"), "run", "--ac-ids", x.AC_ID, "--test-root", str(sb.work),
                "--ac-root", str(sb.ac_root), "--base-ref", sb.base_sha, "--alterations", str(x.full_manifest(sb))],
               sb.work)
    assert out["gate_passed"] is True, out
