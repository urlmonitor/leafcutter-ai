"""
MODULE: test_bo_4400f_2_review_findings
GOAL: Regression tests for review findings on the scratch clean-up: the leftover
    warning never changes the exit code, and a failed test's folder is kept
    however the test came by its tmp_path (BO-4400f-2).
PROOF SHAPE: real pytest subprocesses in a redirected home (see
    _bo4400f2_cleanup_helpers.py); exit codes, output and disk are inspected.
"""
from __future__ import annotations

import sys

import pytest

from ._bo4400f2_cleanup_helpers import sandbox, tree

HELD_OPEN = '''
HELD = []

def test_ok(tmp_path):
    HELD.append(open(tmp_path / "held.txt", "w"))
'''
CLOSE_STDERR = '''
import os, sys
from pathlib import Path
import pytest

@pytest.hookimpl(tryfirst=True)
def pytest_unconfigure(config):
    sys.stderr.close()
    (Path(os.environ["SANDBOX"]) / "stderr-closed").touch()
'''

DYNAMIC_TMP_PATH = '''
def test_fail(request):
    folder = request.getfixturevalue("tmp_path")
    (folder / "evidence.txt").write_text("why")
    assert False, "deliberate"
'''

MODULE_SCOPED = '''
import pytest

@pytest.fixture(scope="module")
def tmp_path(tmp_path_factory):
    return tmp_path_factory.mktemp("shared_by_module")

def test_1_fail(tmp_path):
    (tmp_path / "evidence.txt").write_text("why")
    assert False, "deliberate"

def test_2_pass(tmp_path):
    assert (tmp_path / "evidence.txt").exists()
'''
OTHER_MODULE = '''
import os

def test_3_pass(tmp_path):
    blob = tmp_path / "passed.txt"
    blob.write_text("x")
    os.chmod(blob, 0o400)
'''


@pytest.mark.skipif(sys.platform != "win32", reason="POSIX can delete an open file")
def test_leftover_warning_on_a_closed_stderr_keeps_the_exit_code():
    # covers: BO-4400f-2
    # angle: failure
    # must_catch: an unguarded write of the warning that raises and turns a
    #   green run red
    with sandbox() as box:
        files = {"test_a.py": HELD_OPEN, "conftest.py": CLOSE_STDERR}
        run = box.pytest(box.project("project", files))
        assert "1 passed" in run.stdout, run.stdout[-3000:]
        assert (box.base / "stderr-closed").exists(), "setup: stderr was never closed"
        assert box.items(), "setup: the open file should have blocked the removal"
        assert run.returncode == 0, run.stdout[-3000:]


@pytest.mark.parametrize("args", [[], ["-n", "1"]], ids=["single-process", "xdist"])
def test_folder_requested_dynamically_by_a_failed_test_is_kept(args):
    # covers: BO-4400f-2
    # angle: discrimination
    # must_catch: finding the folder only through the test's declared arguments
    with sandbox() as box:
        run = box.pytest(box.project("project", {"test_a.py": DYNAMIC_TMP_PATH}), *args)
        assert run.returncode == 1 and "1 failed" in run.stdout, run.stdout[-3000:]
        assert list(box.scratch.rglob("evidence.txt")), (
            f"the failed test's file is gone; left: {tree(box.base / 'home')}"
        )


def test_folder_shared_by_a_failed_and_a_later_passed_test_is_kept():
    # covers: BO-4400f-2
    # angle: discrimination
    # must_catch: the later passed test releasing the folder the failed one
    #   used, and the opposite: keeping every folder of a red run
    with sandbox() as box:
        files = {"test_a.py": MODULE_SCOPED, "test_b.py": OTHER_MODULE}
        run = box.pytest(box.project("project", files))
        assert run.returncode == 1, run.stdout[-3000:]
        assert "1 failed, 2 passed" in run.stdout, run.stdout[-3000:]
        left = tree(box.home)
        assert list(box.scratch.rglob("evidence.txt")), f"the shared folder is gone; left: {left}"
        assert not list(box.scratch.rglob("passed.txt")), f"a passed test's folder stayed: {left}"
