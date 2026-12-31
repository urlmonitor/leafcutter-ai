"""Tests for the existing-tests command (criterion DK-900b-1-xi).

The command scripts/build_orchestration/existing_tests.py must run a list of
existing test files against an uncommitted change and name the tests the change
breaks. Every test runs the real script in a subprocess against a real git
project with a space in its folder name.
"""
# criterion: DK-900b-1-xi

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "build_orchestration" / "existing_tests.py"

SHOP_OLD = "def price():\n    return 1\n\n\ndef name():\n    return 'a'\n"
SHOP_NEW = "def price():\n    return 2\n\n\ndef name():\n    return 'a'\n"
SHOP_NO_PRICE = "def name():\n    return 'a'\n"

HEAD = (
    "import sys\nimport pathlib\n"
    "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))\n"
)

TESTS = {
    "test_price.py": HEAD + "import pytest\nfrom shop import price\n\n\n"
    "def test_price():\n    assert price() == 1\n\n\n"
    "def test_kind():\n    assert isinstance(price(), int)\n",
    "test_red.py": HEAD + "from shop import price\n\n\ndef test_red():\n    assert price() == 7\n",
    "test_name.py": HEAD + "from shop import name\n\n\ndef test_name():\n    assert name() == 'a'\n",
    "test_program.py": HEAD + "import pytest\n\n"
    "pytest.importorskip('no_such_module_dk900b1xi')\n\n\ndef test_program():\n    assert True\n",
    "test_system.py": HEAD + "import pytest\n\n\n"
    "@pytest.mark.skipif(True, reason='not on this machine')\ndef test_system():\n    assert True\n",
    "test_slow.py": HEAD + "import time\nfrom shop import price\n\n\n"
    "def test_slow():\n    time.sleep(16)\n    assert price() == 1\n",
    "test_writes.py": HEAD + "import pathlib\n\nROOT = pathlib.Path(__file__).resolve().parent.parent\n\n\n"
    "def test_writes():\n"
    "    (ROOT / 'note.txt').write_text('written by a test')\n"
    "    (ROOT / 'shop.py').write_text('')\n"
    "    (ROOT / 'left.txt').write_text('left')\n",
    "page.test.ts": "test('page', () => { expect(1).toBe(1); });\n",
}


def _git(root, *args):
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=root, capture_output=True, text=True, check=True,
    )
    return done.stdout


def _project(tmp_path, names, shop_new=SHOP_NEW, extra=None):
    root = tmp_path / "my project"
    (root / "tests").mkdir(parents=True)
    (root / "shop.py").write_text(SHOP_OLD)
    for n in names:
        (root / "tests" / n).write_text(TESTS[n])
    for n, text in (extra or {}).items():
        (root / "tests" / n).write_text(text)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    (root / "shop.py").write_text(shop_new)
    return root


def _check(root, *names, limit=300, code=0):
    listed = [n if "/" in n else "tests/" + n for n in names]
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--test-root", str(root), "--limit-seconds", str(limit)],
        input=json.dumps(listed), capture_output=True, text=True, timeout=900,
    )
    assert done.returncode == code, (done.returncode, done.stdout, done.stderr[-2000:])
    return json.loads(done.stdout)


def test_a_test_the_change_breaks_is_named_with_its_error(tmp_path):
    # covers: DK-900b-1-xi
    # angle: criterion
    """Names tests/test_price.py::test_price with its error text."""
    root = _project(tmp_path, ["test_price.py", "test_name.py"])
    answer = _check(root, "test_price.py", "test_name.py")
    assert answer["failing_tests"] == ["tests/test_price.py::test_price"]
    assert len(answer["errors"]) == 1
    assert "2 == 1" in json.dumps(answer["errors"][0])
    assert answer["not_run"] == []
    assert answer["skipped"] == []


def test_a_test_that_failed_before_the_change_is_told_apart(tmp_path):
    # covers: DK-900b-1-xi
    # angle: discrimination
    """A test red at the last commit is failed_before, not broken."""
    root = _project(tmp_path, ["test_red.py", "test_price.py"])
    answer = _check(root, "test_red.py", "test_price.py")
    assert answer["failed_before"] == ["tests/test_red.py::test_red"]
    assert answer["failing_tests"] == ["tests/test_price.py::test_price"]


def test_a_file_that_no_longer_loads_is_broken(tmp_path):
    # covers: DK-900b-1-xi
    # angle: failure
    """A file the change keeps from loading is named by its path."""
    root = _project(tmp_path, ["test_price.py", "test_system.py"], shop_new=SHOP_NO_PRICE)
    answer = _check(root, "test_price.py", "test_system.py")
    assert answer["failing_tests"] == ["tests/test_price.py"]
    assert answer["failed_before"] == []


def test_after_the_limit_the_rest_is_named_and_the_results_so_far_are_kept(tmp_path):
    # covers: DK-900b-1-xi
    # angle: boundary
    """The slow test began in time; the next file is not_run, not skipped."""
    root = _project(tmp_path, ["test_slow.py", "test_price.py"])
    answer = _check(root, "test_slow.py", "test_price.py", limit=15)
    assert answer["failing_tests"] == ["tests/test_slow.py::test_slow"]
    assert answer["not_run"] == ["tests/test_price.py"]
    assert answer["skipped"] == []


def test_what_cannot_run_here_is_named(tmp_path):
    # covers: DK-900b-1-xi
    # angle: criterion
    """All-skipped, module-skipped and non-Python files are named."""
    root = _project(tmp_path, ["test_program.py", "test_system.py", "test_name.py"],
                    extra={"page.test.ts": TESTS["page.test.ts"]})
    answer = _check(root, "test_program.py", "test_system.py", "page.test.ts", "test_name.py")
    assert sorted(answer["skipped"]) == ["tests/test_program.py", "tests/test_system.py"]
    assert answer["not_run"] == ["tests/page.test.ts"]
    assert answer["failing_tests"] == []


def test_the_project_itself_is_not_touched(tmp_path):
    # covers: DK-900b-1-xi
    # angle: real_artifact
    """Whatever the tests write, the project stays as it was."""
    root = _project(tmp_path, ["test_writes.py", "test_red.py"])
    status_before = _git(root, "status", "--porcelain")
    shop_before = (root / "shop.py").read_text()
    _check(root, "test_writes.py", "test_red.py")
    assert not (root / "note.txt").exists()
    assert not (root / "left.txt").exists()
    assert (root / "shop.py").read_text() == shop_before == SHOP_NEW
    assert _git(root, "status", "--porcelain") == status_before


def test_a_run_without_a_result_says_so(tmp_path):
    # covers: DK-900b-1-xi
    # angle: failure
    """A crashing test run is exit 2 with an error, never an empty broken list."""
    root = _project(tmp_path, ["test_price.py"],
                    extra={"conftest.py": "raise RuntimeError('conftest broke')\n"})
    answer = _check(root, "test_price.py", code=2)
    assert "no result" in answer["error"]
    assert "failing_tests" not in answer
