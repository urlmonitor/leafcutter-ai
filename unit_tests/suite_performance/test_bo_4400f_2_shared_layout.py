"""
MODULE: test_bo_4400f_2_shared_layout
GOAL: The process that starts a run removes that run's shared reference layout
    from the temp folder, after all workers, and no other run's (BO-4400f-2).
PROOF SHAPE: real pytest runs, with and without xdist, in a redirected temp
    folder. The suites create an artificial folder at the path the production
    module itself computes for the run (``run_base_dir()``); no build.py spawn.
"""
from __future__ import annotations

import pytest

from ._bo4400f2_cleanup_helpers import PYTEST_INI, sandbox

MAKE_LAYOUT = '''
import os
from scripts.suite_performance._shared_layout_coordination import run_base_dir

def make_layout():
    folder = run_base_dir() / "private"
    folder.mkdir(parents=True, exist_ok=True)
    blob = folder / "blob"
    if not blob.exists():
        blob.write_text("x")
        os.chmod(blob, 0o400)
    assert run_base_dir().parent.name == "systemtmp", run_base_dir()
'''
GREEN = MAKE_LAYOUT + "\ndef test_a():\n    make_layout()\n"
RED = GREEN + "    assert False, 'deliberate'\n"

# One worker finishes its whole session while the other still needs the layout.
WORKER_CONFTEST = '''
import os
from pathlib import Path
import pytest

@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_sessionfinish(session):
    result = yield
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if worker:
        (Path(os.environ["SANDBOX"]) / f"finished-{worker}").touch()
    return result
'''
TWO_WORKERS = MAKE_LAYOUT + '''
import time
from pathlib import Path

def wait_for(condition, what):
    deadline = time.monotonic() + 30
    while not condition():
        assert time.monotonic() < deadline, f"setup: {what} never happened"
        time.sleep(0.05)

def test_quick():
    make_layout()

def test_slow():
    wait_for(run_base_dir().is_dir, "layout creation")
    wait_for(lambda: list(Path(os.environ["SANDBOX"]).glob("finished-*")), "other worker's end")
    time.sleep(1)
    assert (run_base_dir() / "private" / "blob").is_file(), "layout removed under a live worker"
'''

NESTED = MAKE_LAYOUT + f'''
import subprocess, sys
from pathlib import Path

def test_nested_run():
    make_layout()
    inner = Path(os.environ["SANDBOX"]) / "inner"
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-c", {str(PYTEST_INI)!r}, "--rootdir", str(inner),
         "--confcutdir", str(inner), "-p", "no:cacheprovider"],
        cwd=inner, capture_output=True, text=True, timeout=60,
    )
    assert run.returncode == 0 and "1 passed" in run.stdout, run.stdout + run.stderr
    assert (run_base_dir() / "private" / "blob").is_file(), "nested run removed the parent's layout"
'''
# The nested run sees the parent's layout under the inherited run key.
INNER = MAKE_LAYOUT + '''
def test_inner():
    assert (run_base_dir() / "private" / "blob").is_file(), "setup: run key not inherited"
'''


@pytest.mark.parametrize(("source", "exit_code"), [(GREEN, 0), (RED, 1)], ids=["green", "red"])
def test_run_removes_its_own_layout_and_no_other(source, exit_code):
    # covers: BO-4400f-2
    # angle: criterion
    # must_catch: removing every folder with the layout prefix
    with sandbox() as box:
        foreign = box.add_layout("foreign-run")
        run = box.pytest(box.project("project", {"test_a.py": source}))
        assert run.returncode == exit_code, run.stdout[-3000:]
        assert (foreign / "content.txt").is_file(), "another run's layout was removed"
        assert box.layouts() == ["foreign-run"], "this run's own layout is still there"


def test_layout_is_removed_when_the_caller_owns_the_basetemp():
    # covers: BO-4400f-2
    # angle: discrimination
    # must_catch: layout removal tied to the scratch item, which such a run lacks
    with sandbox() as box:
        basetemp = box.base / "own-basetemp"
        source = GREEN + "\ndef test_b(tmp_path):\n    (tmp_path / 'mine.txt').write_text('x')\n"
        run = box.pytest(box.project("project", {"test_a.py": source}), f"--basetemp={basetemp}")
        assert run.returncode == 0, run.stdout[-3000:]
        assert list(basetemp.rglob("mine.txt")), "the caller's own basetemp was cleaned"
        assert box.layouts() == []


def test_xdist_layout_survives_until_the_last_worker_and_is_then_removed():
    # covers: BO-4400f-2
    # angle: criterion
    # must_catch: a worker removing the layout at the end of its own session
    with sandbox() as box:
        foreign = box.add_layout("foreign-run")
        project = box.project("project", {"test_a.py": TWO_WORKERS, "conftest.py": WORKER_CONFTEST})
        run = box.pytest(project, "-n", "2")
        assert run.returncode == 0 and "2 passed" in run.stdout, run.stdout[-3000:]
        assert (foreign / "content.txt").is_file(), "another run's layout was removed"
        assert box.layouts() == ["foreign-run"], "this run's own layout is still there"


def test_nested_run_leaves_the_parents_layout_to_the_parent():
    # covers: BO-4400f-2
    # angle: discrimination
    # must_catch: a nested run deleting whatever run_key() names, which is the
    #   parent's key when PYTEST_XDIST_TESTRUNUID is inherited
    with sandbox() as box:
        box.project("inner", {"test_inner.py": INNER})
        run = box.pytest(box.project("project", {"test_a.py": NESTED}), "-n", "1")
        assert run.returncode == 0 and "1 passed" in run.stdout, run.stdout[-3000:]
        assert box.layouts() == [], "the parent run did not remove its own layout"


def test_nested_xdist_run_removes_its_own_layout_not_the_inherited_one():
    # covers: BO-4400f-2
    # angle: discrimination
    # must_catch: the controller cleaning up the inherited key instead of the
    #   one it gave its own workers
    with sandbox() as box:
        parent = box.add_layout("parent-run")
        run = box.pytest(
            box.project("project", {"test_a.py": GREEN}), "-n", "1",
            env={"PYTEST_XDIST_TESTRUNUID": "parent-run", "PYTEST_XDIST_WORKER": "gw0"},
        )
        assert run.returncode == 0, run.stdout[-3000:]
        assert (parent / "content.txt").is_file(), "the parent's layout was removed"
        assert box.layouts() == ["parent-run"], "the nested run's own layout is still there"
