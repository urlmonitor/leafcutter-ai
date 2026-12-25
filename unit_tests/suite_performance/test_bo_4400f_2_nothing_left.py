"""
MODULE: test_bo_4400f_2_nothing_left
GOAL: A run without a failed test leaves nothing in the scratch root, whatever
    it wrote and however it ended (BO-4400f-2).
PROOF SHAPE: real pytest subprocesses in a redirected home; disk is inspected
    afterwards. Exit codes are asserted so that no case passes because pytest
    did something other than intended.
"""
from __future__ import annotations

import sys

import pytest

from ._bo4400f2_cleanup_helpers import link_dir, sandbox, tree

PASSING = "def test_ok(tmp_path):\n    (tmp_path / 'f.txt').write_text('x')\n"

READ_ONLY = '''
import os, stat

def test_ok(tmp_path):
    objects = tmp_path / ".git" / "objects"
    objects.mkdir(parents=True)
    blob = objects / "blob"
    blob.write_text("x")
    os.chmod(blob, stat.S_IREAD)
'''

HELD_OPEN = '''
HELD = []

def test_ok(tmp_path):
    HELD.append(open(tmp_path / "held.txt", "w"))
'''

LINKED = '''
import os
from pathlib import Path
from unit_tests.suite_performance._bo4400f2_cleanup_helpers import link_dir

def test_ok(tmp_path):
    link_dir(tmp_path / "link", Path(os.environ["SANDBOX"]) / "outside")
    blob = tmp_path / "blob"
    blob.write_text("x")
    os.chmod(blob, 0o400)
'''

INTERRUPT = "def test_stop(tmp_path):\n    raise KeyboardInterrupt\n"

USAGE_CONFTEST = '''
import pytest

def pytest_configure(config):
    raise pytest.UsageError("deliberate usage error after the scratch item exists")
'''


def test_green_run_removes_its_folder_with_read_only_files():
    # covers: BO-4400f-2
    # angle: criterion
    # must_catch: rmtree(ignore_errors=True) silently keeps read-only git objects
    with sandbox() as box:
        run = box.pytest(box.project("project", {"test_a.py": READ_ONLY}))
        assert run.returncode == 0 and "1 passed" in run.stdout, run.stdout[-3000:]
        assert box.items() == [], tree(box.scratch)


def test_green_run_does_not_follow_a_junction_out_of_its_folder():
    # covers: BO-4400f-2
    # angle: discrimination
    # must_catch: a forced removal that empties or unlocks the junction's target
    with sandbox() as box:
        outside = box.base / "outside"
        outside.mkdir()
        precious = outside / "precious.txt"
        precious.write_text("keep", encoding="utf-8")
        precious.chmod(0o400)
        mode = precious.stat().st_mode
        run = box.pytest(box.project("project", {"test_a.py": LINKED}))
        assert run.returncode == 0 and "1 passed" in run.stdout, run.stdout[-3000:]
        assert precious.read_text(encoding="utf-8") == "keep"
        assert precious.stat().st_mode == mode, "the target's read-only flag was changed"
        assert box.items() == [], tree(box.scratch)


@pytest.mark.skipif(sys.platform != "win32", reason="POSIX can delete an open file")
def test_leftover_of_a_green_run_is_warned_about_and_keeps_the_exit_code():
    # covers: BO-4400f-2
    # angle: failure
    # must_catch: a removal failure that is swallowed, or that turns the run red
    with sandbox() as box:
        run = box.pytest(box.project("project", {"test_a.py": HELD_OPEN}))
        assert "1 passed" in run.stdout, run.stdout[-3000:]
        assert run.returncode == 0, run.stdout[-3000:]
        left = box.items()
        assert len(left) == 1, "setup: the open file should have blocked the removal"
        assert str(left[0]) in run.stdout, (
            f"no warning names the leftover {left[0]}:\n{run.stdout[-3000:]}"
        )


@pytest.mark.parametrize(
    ("files", "args", "exit_code"),
    [
        pytest.param({"test_a.py": PASSING}, ["--collect-only"], 0, id="collect-only"),
        pytest.param({"test_a.py": PASSING}, ["-k", "matches_nothing"], 5, id="nothing-selected"),
        pytest.param({"test_a.py": PASSING}, ["--markers"], 0, id="markers"),
        pytest.param({"test_a.py": PASSING}, ["--help"], 0, id="help"),
        pytest.param({"test_a.py": PASSING}, ["missing_file.py"], 4, id="usage-missing-path"),
        pytest.param(
            {"test_a.py": PASSING, "conftest.py": USAGE_CONFTEST}, ["test_a.py"], 4,
            id="usage-during-configure",
        ),
        pytest.param({"test_a.py": INTERRUPT}, [], 2, id="ctrl-c"),
    ],
)
def test_run_without_a_failed_test_leaves_no_folder(files, args, exit_code):
    # covers: BO-4400f-2
    # angle: boundary
    # must_catch: cleanup only in sessionfinish, which --markers, --help and a
    #   usage error during configure never reach
    with sandbox() as box:
        run = box.pytest(box.project("project", files), *args)
        assert run.returncode == exit_code, run.stdout[-3000:]
        # The plugin creates the scratch root with the item, so its existence
        # shows that there was something to remove.
        assert box.scratch.is_dir(), "setup: this run never created a scratch item"
        assert box.items() == [], tree(box.scratch)


def test_link_helper_really_links():
    # covers: BO-4400f-2
    # angle: boundary
    # Guards the junction tests against passing with a plain folder.
    with sandbox() as box:
        target = box.base / "target"
        target.mkdir()
        link_dir(box.base / "link", target)
        (target / "seen.txt").write_text("x", encoding="utf-8")
        assert (box.base / "link" / "seen.txt").exists()
