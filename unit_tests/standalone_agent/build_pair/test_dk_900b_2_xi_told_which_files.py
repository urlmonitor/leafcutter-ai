"""DK-900b-2-xi: a Python test writer is told which files it may write and what counts as red."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kernel.standalone_agent.families import build_authors
from kernel.standalone_agent.families.build_case import BuildCase
from unit_tests.standalone_agent.build_pair import _build_pair_support as sup

TOLD = ("test_*.py", "__init__.py", "conftest.py", "refuses the whole answer",
        "asserts that its file exists")


def _frame(design, producer="python-coder"):
    case = BuildCase(ac=sup.AC_ID, criteria="c", design=design, targets={}, supplied_tests={},
                     source_hash="h", producer=producer)
    return " ".join(build_authors.prompt(case, SimpleNamespace(goal="g"), {})[0].split())


def test_the_model_that_writes_the_tests_is_told_the_rules(
        deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900b-2-xi
    # angle: reachability
    ws = sup.build_workspace(tmp_path, sup.WRITER)
    calls = sup.fake_claude(monkeypatch, sup.reply(sup.WRITER))

    sup.cli_run(deployed, ws, sup.WRITER, monkeypatch, capsys)

    system = " ".join(calls[0]["system"].split())
    for words in (*TOLD, "in unit_tests/shop"):
        assert words in system, words


def test_every_designed_folder_is_named():
    # covers: DK-900b-2-xi
    # angle: criterion
    frame = _frame([{"name": "test_a", "target_dir": "unit_tests/a/"},
                    {"name": "test_b", "target_dir": "tests/b"}])

    assert "unit_tests/a/" in frame and "tests/b" in frame


@pytest.mark.parametrize("design, producer", [
    ([], "python-coder"),
    ([{"name": "test_a", "target_dir": "web/__tests__/"}], "frontend-coder"),
], ids=["coder", "web test writer"])
def test_the_others_are_told_nothing_new(design, producer):
    # covers: DK-900b-2-xi
    # angle: discrimination
    frame = _frame(design, producer)

    assert "conftest.py" not in frame and "asserts that its file exists" not in frame
    assert "asserts that its file exists" in _frame([{"name": "test_a", "target_dir": "tests/"}])
