"""
MODULE: unit_tests/ac_store/_via_writer_done_proof.py
GOAL: Make a temporary store a real git work tree that holds a passing ``# covers:`` test
    for each named record, so a ``*_via_writer.py`` regression file whose subject is NOT the
    done rule can still write work_status done through the AC-record writer (ACS-1800e: the
    writer refuses done without a passing done proof found under a git work-tree root).
BUSINESS CONTEXT: The proof is real: ``git init`` plus a real test file the oracle runs;
    nothing about the gate is switched off or mocked.
"""
from __future__ import annotations

import subprocess
from pathlib import Path


def make_proof_tree(root: Path, ac_ids: list[str]) -> None:
    """``git init`` *root* and add one passing test tagged ``# covers: <id>`` per id under unit_tests/."""
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True, timeout=60)
    tests = root / "unit_tests"
    tests.mkdir(exist_ok=True)
    for ac_id in ac_ids:
        name = "".join(ch if ch.isalnum() else "_" for ch in ac_id).lower()
        (tests / f"test_proof_{name}.py").write_text(
            f"def test_proof_{name}():\n    # covers: {ac_id}\n    assert True\n", encoding="utf-8")
