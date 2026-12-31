"""
MODULE: unit_tests/gates_give_a_verdict/test_gate_pytest_child_encoding.py
GOAL: RED tests: the red gate, the green gate and the wrong-version check give a verdict
    whatever bytes their pytest child writes, and run that child in UTF-8 mode.
BUSINESS CONTEXT: On Windows the child wrote cp1252 while the gate, started with
    ``-X utf8``, decoded as UTF-8. The plugin's long dash (byte 0x97) then stopped the
    gate without any JSON. The child here writes that byte itself, so it fails on any OS.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from unit_tests.gates_give_a_verdict import _child_gate_support as g

_WRITES_A_CP1252_DASH = r'''
import os


def pytest_sessionfinish(session):
    os.write(1, b"note \x97 written by a plugin\n")
    os.write(2, b"note \x97 written by a plugin\n")
'''

_RECORDS_ITS_MODE = '''
import sys


def pytest_sessionfinish(session):
    with open({report!r}, "a", encoding="utf-8") as fh:
        fh.write(f"{{sys.flags.utf8_mode}}\\n")
'''


@pytest.mark.parametrize("gate", g.GATES)
def test_gate_gives_a_verdict_when_the_child_writes_a_byte_that_is_not_utf8(tmp_path: Path, gate: str):
    # covers: DK-900b-1
    # covers: BO-2400a-3
    # covers: BO-2500a-2
    # covers: TQ-500g-1
    # angle: failure
    getattr(g, gate)(tmp_path, _WRITES_A_CP1252_DASH)


@pytest.mark.parametrize("gate", g.GATES)
def test_gate_runs_its_pytest_child_in_utf8_mode(tmp_path: Path, gate: str):
    # covers: DK-900b-1
    # angle: seam
    report = tmp_path / "utf8_mode.txt"
    getattr(g, gate)(tmp_path, _RECORDS_ITS_MODE.format(report=str(report)))
    modes = report.read_text(encoding="utf-8").split()
    assert modes and set(modes) == {"1"}, f"utf8_mode of the gate's pytest child processes: {modes}"
