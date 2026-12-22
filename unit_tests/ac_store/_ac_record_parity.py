"""
MODULE: unit_tests/ac_store/_ac_record_parity.py
GOAL: Runner for the regression-parity proofs of ACS-1800a-2, -4 and -5.

A regression file is "pointed at the writer" (ACS-1800a-2 notes) when its subject
call is replaced by ac_record.set_field with no assertion deleted, loosened or
skipped.  The adapted copy of each original lives NEXT TO it in unit_tests/ac_store/
as ``<original stem>_via_writer.py`` (same directory depth as the originals, so
their repo-root arithmetic still holds).  This runner:

1. requires the adapted copy to exist,
2. requires it to collect exactly as many tests as the committed original,
3. runs it under pytest in a subprocess with the call-counting plugin,
4. requires exit 0, every collected test passed, nothing skipped / xfailed, and
   at least one set_field call per test.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
AC_STORE_TESTS = REPO_ROOT / "unit_tests" / "ac_store"
ORIGINALS = {
    "test_acs200f_3_mark_ac_done_anchored_write": AC_STORE_TESTS / "test_acs200f_3_mark_ac_done_anchored_write.py",
    "test_ki_bo_003_ac_yaml_preservation": REPO_ROOT / "unit_tests" / "build_orchestration" / "test_ki_bo_003_ac_yaml_preservation.py",
    "test_bo2400e_4_crlf_preservation": REPO_ROOT / "unit_tests" / "build_orchestration" / "test_bo2400e_4_crlf_preservation.py",
    "test_acd_1200b_5_ii": AC_STORE_TESTS / "test_acd_1200b_5_ii.py",
}


def adapted_path(stem: str) -> Path:
    """Return the path of the adapted copy for original *stem*."""
    return AC_STORE_TESTS / f"{stem}_via_writer.py"


def _pytest(args: list[str], env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(AC_STORE_TESTS), str(REPO_ROOT / "scripts" / "ac_store"), str(REPO_ROOT)]
    )
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update(env_extra or {})
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", *args],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=300, check=False, env=env,
    )


def collected_count(path: Path) -> int:
    """Number of tests pytest collects from *path*."""
    proc = _pytest(["--collect-only", "-q", str(path)])
    match = re.search(r"(\d+) tests? collected", proc.stdout)
    assert match, f"could not read the collected count of {path.name}:\n{proc.stdout[-500:]}"
    return int(match.group(1))


def assert_parity(stem: str, tmp_path: Path) -> None:
    """Assert the adapted copy of original *stem* runs green against the writer."""
    original = ORIGINALS[stem]
    adapted = adapted_path(stem)
    assert original.exists(), f"the committed original {original} is gone"
    assert adapted.exists(), f"no adapted copy {adapted.name}: the regression file is not pointed at the writer"
    expected = collected_count(original)
    assert collected_count(adapted) == expected, "the adapted copy collects a different number of tests"
    log = tmp_path / f"{stem}.calls"
    proc = _pytest(
        ["-q", "-rsxX", "-p", "_ac_record_call_counter", str(adapted)],
        {"AC_RECORD_CALL_LOG": str(log)},
    )
    tail = proc.stdout[-1500:] + proc.stderr[-500:]
    assert proc.returncode == 0, tail
    passed = re.search(r"(\d+) passed", proc.stdout)
    assert passed and int(passed.group(1)) == expected, tail
    for word in ("skipped", "xfailed", "xpassed", "deselected", "error"):
        assert word not in proc.stdout.splitlines()[-1], tail
    calls = log.read_text(encoding="utf-8").count("set_field") if log.exists() else 0
    assert calls >= expected, f"set_field called {calls} times for {expected} tests"
