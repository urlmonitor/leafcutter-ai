"""TQ-100c-2-iv: a covering test inside a class is judged by its own result.

Suites are written to disk, read with the check's own tag reader and run with real
pytest.  Tag lines are assembled, so this file carries no literal tag for them.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.ac_store import _linkage_downgrade
from scripts.ac_store.linkage_integrity_check import records_from_test_root
from unit_tests.ac_store import _tq_100b_1_support as sup
from unit_tests.ac_store import _tq_100c_support as c

_AC = "ZZ-109-ac"
_TAG = f"{c.TAG}{_AC}"


def _suite(root: Path, text: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "test_covering.py").write_text(text.replace("TAG", _TAG), encoding="utf-8")
    return root


def _judged(root: Path) -> tuple[list[str], list[str]]:
    """Return the names of the covering tests as read, and those judged failing."""
    records = records_from_test_root(root)
    failing = _linkage_downgrade.failing_tests(root, records)
    return [rec["function"] for rec in records], [rec["function"] for rec in failing]


def test_equal_names_in_several_classes_are_judged_each_by_its_own_result(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iv
    # angle: discrimination
    """The same method name in three classes, one nested, and in the module; two of the four fail."""
    names, failing = _judged(_suite(
        tmp_path / "suite",
        "class TestA:\n    def test_same(self):\n        TAG\n        assert True\n\n"
        "    class TestInner:\n        def test_same(self):\n            TAG\n            assert False\n\n\n"
        "class TestB:\n    TAG\n    def test_same(self):\n        assert False\n\n\n"
        "def test_same():\n    TAG\n    assert True\n",
    ))
    assert sorted(names) == ["TestA::TestInner::test_same", "TestA::test_same", "TestB::test_same", "test_same"]
    assert sorted(failing) == ["TestA::TestInner::test_same", "TestB::test_same"]


def test_a_failing_test_in_a_class_is_still_reported(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iv
    # angle: failure
    """One healthy and one failing test in a unittest and in a pytest class: the failing ones are reported."""
    _, failing = _judged(_suite(
        tmp_path / "suite",
        "import unittest\n\n\nclass TestUnit(unittest.TestCase):\n    def test_good(self):\n        TAG\n        self.assertTrue(True)\n\n"
        "    def test_bad(self):\n        TAG\n        self.assertTrue(False)\n\n\n"
        "class TestPlain:\n    def test_good(self):\n        TAG\n        assert True\n\n"
        "    def test_bad(self):\n        TAG\n        assert False\n",
    ))
    assert failing == ["TestUnit::test_bad", "TestPlain::test_bad"]


_HEALTHY = "class TestA:\n    def test_x(self):\n        assert True\n\n\n"
_FAILS = "    def test_{}(self):\n        {}assert False\n"


@pytest.mark.parametrize(
    "text",
    [
        _HEALTHY + "# note\nTAG\nclass TestB:\n" + _FAILS.format("y", ""),
        _HEALTHY + "import unittest\n\n\n@unittest.skipUnless(True, '')\nTAG\nclass TestB:\n" + _FAILS.format("y", ""),
        "import pytest\n\n\n" + _HEALTHY[:-2] + "    TAG\n    @pytest.mark.parametrize('n', [1])\n"
        "    def test_y(self, n):\n        assert False\n",
        _HEALTHY + "if True:\n    class TestB:\n        def test_x(self):\n            TAG\n            assert False\n",
        _HEALTHY + "def make():\n    class TestB:\n        def test_x(self):\n            TAG\n            assert False\n"
        "    return TestB\n\n\nTestMade = make()\n",
        "class TestA:\n" + _FAILS.format("x", "TAG\n        ") + "\n\n" + _HEALTHY,
        "class TestA:\n" + _FAILS.format("x", "TAG\n        ") + "\n    def test_x(self):\n        assert True\n",
        "class TestA:\n" + _FAILS.format("x", "TAG\n        ") + "\n\nif True:\n    class TestA:\n"
        "        def test_x(self):\n            assert True\n",
        "class TestA:\n" + _FAILS.format("x", "TAG\n        ") + "\n    test_x = lambda self: None\n",
        _HEALTHY[:-2] + "\n    def _helper(self):\n        TAG\n        assert False\n\n    def test_y(self):\n        self._helper()\n",
        "class TestA:\n    ok = True\n\n    def test_x(self):\n        TAG\n        assert self.ok\n\n\n"
        "class TestChild(TestA):\n    ok = False\n",
        "class Base:\n    def test_x(self):\n        assert True\n\n\nclass TestA(Base):\n    if False:\n\n"
        "        def test_x(self):\n            TAG\n            assert False\n",
    ],
    ids=[
        "above a class", "between a class and its decorator", "above a decorator", "class in an if block",
        "class made in a function", "class defined twice", "method defined twice", "second definition in an if block",
        "name assigned again", "in a helper", "inherited by another class",
        "switched off in front of an inherited test",
    ],
)
def test_a_tag_whose_own_test_is_not_certain_still_blocks(tmp_path: Path, text: str) -> None:
    # covers: TQ-100c-2-iv
    # angle: discrimination
    """The test the tag belongs to fails while another one, which the reader or pytest takes for it, passes."""
    names, failing = _judged(_suite(tmp_path / "suite", text))
    assert len(failing) == len(names) == 1


def test_a_test_outside_a_class_is_read_and_named_as_before(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iv
    # angle: boundary
    """A module-level test keeps its bare name; the reported id stays <file:line>::<function> for both kinds."""
    root = _suite(
        tmp_path / "suite",
        "def test_plain():\n    TAG\n    assert True\n\n\nclass TestA:\n    def test_in_class(self):\n        TAG\n        assert True\n",
    )
    file = root / "test_covering.py"
    records = {rec["function"]: rec["test_id"] for rec in records_from_test_root(root)}
    assert records == {"test_plain": f"{file}:2::test_plain", "TestA::test_in_class": f"{file}:8::test_in_class"}


def test_a_test_pytest_does_not_collect_still_blocks(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iv
    # angle: boundary
    """A tag in a base class pytest does not collect by itself: reported as before, the subclass test is not."""
    _, failing = _judged(_suite(
        tmp_path / "suite",
        "class Base:\n    def test_inherited(self):\n        TAG\n        assert True\n\n\n"
        "class TestChild(Base):\n    def test_own(self):\n        TAG\n        assert True\n",
    ))
    assert failing == ["test_inherited"]


def test_reopening_a_requirement_with_class_tests_blocks_only_while_one_fails(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iv
    # angle: reachability
    """Through the entry point in a git repository: healthy class tests let it pass, a broken one is named."""
    repo = tmp_path / "repo"
    c.init_repo(repo)
    sup.make_store(repo / "store", {_AC: "done"})
    c.commit_all(repo, "done")
    store = sup.make_store(repo / "store", {_AC: "todo"})
    text = (
        "import unittest\n\n\nclass TestUnit(unittest.TestCase):\n    def test_one(self):\n        TAG\n"
        "        self.assertTrue(True)\n\n    def test_two(self):\n        TAG\n        self.assertEqual(1, 1)\n\n\n"
        "class TestPlain:\n    def test_three(self):\n        TAG\n        assert True\n"
    )
    suite = _suite(tmp_path / "suite", text)
    clean = c.run_check(suite, store)
    assert clean.returncode == 0, c.combined(clean)
    _suite(suite, text.replace("assertEqual(1, 1)", "assertEqual(1, 2)"))
    broken = c.run_check(suite, store)
    assert broken.returncode == 1, c.combined(broken)
    named = c.lines_naming(broken, "downgrade-while-failing")
    assert len(named) == 1 and _AC in named[0] and "test_two" in named[0], c.combined(broken)
