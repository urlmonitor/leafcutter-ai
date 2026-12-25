"""
MODULE: test_bo_4400f_2_red_run
GOAL: A red run keeps only the folders of its failed tests, and removes finished
    earlier red runs of the same project path -- and nothing else (BO-4400f-2).
PROOF SHAPE: real red pytest runs in a redirected home. The earlier runs are
    produced by the plugin itself, so the tests need no knowledge of how the
    project path is recorded. Each bystander differs from the removable earlier
    run in ONE property, and each bystander test also asserts that the removable
    run is gone; without that control it would pass on code that prunes nothing.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

from ._bo4400f2_cleanup_helpers import link_dir, sandbox, tree

RED = '''
import os
from pathlib import Path
from unit_tests.suite_performance._bo4400f2_cleanup_helpers import link_dir

def test_pass(tmp_path):
    blob = tmp_path / "passed.txt"
    blob.write_text("x")
    os.chmod(blob, 0o400)

def test_fail(tmp_path):
    evidence = tmp_path / "evidence.txt"
    evidence.write_text("why")
    os.chmod(evidence, 0o400)
    link_dir(tmp_path / "link", Path(os.environ["SANDBOX"]) / "outside")
    assert False, "deliberate"
'''

PASSING = "def test_ok(tmp_path):\n    (tmp_path / 'f.txt').write_text('x')\n"
FAIL_WITHOUT_FOLDER = "def test_fail():\n    assert False, 'deliberate'\n"
SETUP_ERROR = '''
import pytest

@pytest.fixture
def broken():
    raise RuntimeError("deliberate")

def test_never_called(broken):
    pass
'''
FAIL_THEN_INTERRUPT = '''
def test_1_fail(tmp_path):
    (tmp_path / "evidence.txt").write_text("why")
    assert False, "deliberate"

def test_2_stop():
    raise KeyboardInterrupt
'''


def _label(item: Path) -> dict:
    return json.loads((item / "label.json").read_text(encoding="utf-8"))


def _red_run(box, project: Path) -> Path:
    """Run the red suite; return the one new scratch item it left."""
    before = set(box.items())
    run = box.pytest(project)
    assert run.returncode == 1, run.stdout[-3000:]
    assert "1 failed, 1 passed" in run.stdout, run.stdout[-3000:]
    new = [item for item in box.items() if item not in before]
    assert len(new) == 1, f"expected one retained item, got {new}\n{run.stdout[-3000:]}"
    return new[0]


def _copy_of(item: Path, target: Path, **label_changes) -> Path:
    """Copy an item's own records (not its test folders), changing its label."""
    shutil.copytree(item, target, ignore=shutil.ignore_patterns("basetemp"))
    (target / "label.json").write_text(
        json.dumps({**_label(item), **label_changes}), encoding="utf-8"
    )
    (target / "payload.txt").write_text("keep", encoding="utf-8")
    return target


@pytest.fixture(scope="module")
def after_second_red_run():
    """Earlier runs of every kind, then one more red run of project one."""
    with sandbox() as box:
        outside = box.base / "outside"
        outside.mkdir()
        (outside / "precious.txt").write_text("keep", encoding="utf-8")
        one = box.project("one", {"test_a.py": RED})
        two = box.project("two", {"test_a.py": RED})
        other_project = _red_run(box, two)
        earlier = _red_run(box, one)
        ended_pid = _label(earlier)["pid"]

        kept = {
            "other project path": other_project / "label.json",
            "living owner": _copy_of(
                earlier, box.scratch / "pytest-living-owner", pid=os.getpid()
            ) / "payload.txt",
            "fast-lane route": _copy_of(
                earlier, box.scratch / "fast-lane-run", route="fast-lane"
            ) / "payload.txt",
            "quick-fix route": _copy_of(
                earlier, box.scratch / "quick-fix-run", route="quick-fix"
            ) / "payload.txt",
        }
        linked = _copy_of(earlier, box.base / "linked-elsewhere")
        link_dir(box.scratch / "pytest-linked", linked)
        kept["target of a junction in the scratch root"] = linked / "payload.txt"
        kept["target of a junction in a removed run"] = outside / "precious.txt"

        # Exactly the label written before this change: no project path.
        today = {
            "owner_run_id": "pytest-1-abc", "route": "pytest", "pid": ended_pid,
            "host": socket.gethostname(), "created_at": _label(earlier)["created_at"],
        }
        for name, label in {
            "label without a project path": json.dumps(today),
            "unreadable label": "{not json",
            "no label": None,
        }.items():
            folder = box.scratch / f"pytest-{name.replace(' ', '-')}"
            folder.mkdir()
            (folder / "payload.txt").write_text("keep", encoding="utf-8")
            if label is not None:
                (folder / "label.json").write_text(label, encoding="utf-8")
            kept[name] = folder / "payload.txt"

        patch = box.cache / "pre-commit" / "patch1700000000-1"
        patch.parent.mkdir(parents=True)
        patch.write_text("diff", encoding="utf-8")
        os.utime(patch, (1_700_000_000, 1_700_000_000))
        kept["pre-commit patch"] = patch

        latest = _red_run(box, one)
        yield SimpleNamespace(
            earlier_exists=earlier.exists(),
            latest=latest,
            latest_tree=tree(latest),
            survived={name: path.is_file() for name, path in kept.items()},
        )


BYSTANDERS = [
    "other project path", "living owner", "fast-lane route", "quick-fix route",
    "target of a junction in the scratch root", "target of a junction in a removed run",
    "label without a project path", "unreadable label", "no label", "pre-commit patch",
]


def test_red_run_replaces_the_finished_earlier_red_run(after_second_red_run):
    # covers: BO-4400f-2
    # angle: criterion
    # must_catch: red runs of one project piling up without a limit
    state = after_second_red_run
    assert any(p.endswith("evidence.txt") for p in state.latest_tree), state.latest_tree
    assert not state.earlier_exists, "the finished earlier red run is still there"


@pytest.mark.parametrize("bystander", BYSTANDERS)
def test_red_run_never_touches(after_second_red_run, bystander):
    # covers: BO-4400f-2
    # angle: discrimination
    # must_catch: pruning by name or age alone, or through a junction
    state = after_second_red_run
    assert state.survived[bystander], f"removed although it is protected: {bystander}"
    assert not state.earlier_exists, "control: nothing was pruned, so nothing was at risk"


def test_red_run_keeps_only_the_failed_tests_folder(after_second_red_run):
    # covers: BO-4400f-2
    # angle: criterion
    # must_catch: a passed test's read-only files staying behind in a red run
    left = after_second_red_run.latest_tree
    assert any(p.endswith("evidence.txt") for p in left), left
    assert not [p for p in left if "test_pass" in p], left


@pytest.mark.parametrize(
    ("files", "args"),
    [
        pytest.param({"test_a.py": FAIL_WITHOUT_FOLDER}, [], id="failed-without-tmp-path"),
        pytest.param({"test_a.py": "import does_not_exist_anywhere\n"}, [], id="collection-error"),
        pytest.param({"test_a.py": SETUP_ERROR}, [], id="setup-error"),
        pytest.param(
            {"test_a.py": FAIL_WITHOUT_FOLDER, "test_b.py": PASSING}, ["-n", "2"], id="xdist"
        ),
    ],
)
def test_red_run_without_a_failed_tests_folder_leaves_nothing(files, args):
    # covers: BO-4400f-2
    # angle: boundary
    # must_catch: an empty item kept only because the run was red
    with sandbox() as box:
        run = box.pytest(box.project("project", files), *args)
        assert run.returncode == 1, run.stdout[-3000:]
        assert box.scratch.is_dir(), "setup: this run never created a scratch item"
        assert box.items() == [], tree(box.scratch)


def test_green_run_keeps_the_latest_red_run_of_the_project():
    # covers: BO-4400f-2
    # angle: discrimination
    # must_catch: a green run deleting the evidence somebody is still reading
    with sandbox() as box:
        (box.base / "outside").mkdir()
        project = box.project("project", {"test_a.py": RED})
        red = _red_run(box, project)
        (project / "test_a.py").write_text(PASSING, encoding="utf-8")
        run = box.pytest(project)
        assert run.returncode == 0, run.stdout[-3000:]
        assert box.items() == [red], tree(box.scratch)
        assert list(red.rglob("evidence.txt")), tree(red)


def test_interrupted_run_keeps_the_folder_of_a_test_that_failed_before():
    # covers: BO-4400f-2
    # angle: discrimination
    # must_catch: treating every interrupted run as having nothing to keep
    with sandbox() as box:
        run = box.pytest(box.project("project", {"test_a.py": FAIL_THEN_INTERRUPT}))
        assert run.returncode == 2, run.stdout[-3000:]
        assert list(box.scratch.rglob("evidence.txt")), tree(box.scratch)
