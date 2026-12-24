"""DK-700a-5-vii / -xi: support files beside supplied tests, Windows device names, mutates
entries that name no surface, and test files the python-coder may not edit.
"""

from __future__ import annotations

import json

import pytest

from unit_tests.standalone_agent.build_pair import _build_pair_support as s

pytestmark = pytest.mark.shared_layout_mutator

ROLES = [s.WRITER, s.CODER]
ANYWHERE = {"read_roots": ["."], "write_mode": "proposal-only"}
SUPPORT = {
    "helper.py": ("unit_tests/shop/helper.py", "STOCK = 0\n"),
    "conftest.py": ("unit_tests/shop/conftest.py",
                    "import pytest\n\n\n@pytest.fixture\ndef stock():\n    return 0\n"),
}
CAMEL_CASE_TEST = """import unittest

from src.shop.availability import availability


class SoldOut(unittest.TestCase):
    def testSoldOut(self):
        self.assertEqual(availability(0), "notify-me")
"""


def _run_coder(deployed, workspace, supplied: list[str], monkeypatch, capsys):
    """One live coder run whose reply consumes exactly ``supplied``."""
    text = json.loads(s.reply(s.CODER))
    text["output"]["consumed_tests"] = supplied
    calls = s.fake_claude(monkeypatch, json.dumps(text))
    code, receipt = s.cli_run(deployed, workspace, s.CODER, monkeypatch, capsys,
                              supplied_tests=supplied)
    return calls, code, receipt


@pytest.mark.parametrize("support", list(SUPPORT))
def test_supplied_tests_may_include_a_support_file(
    deployed, tmp_path, monkeypatch, capsys, support,
):
    # covers: DK-700a-5-xi
    # angle: boundary
    workspace = s.build_workspace(tmp_path, s.CODER)
    name, text = SUPPORT[support]
    s.put(workspace / name, text)
    calls, code, receipt = _run_coder(
        deployed, workspace, [s.SUPPLIED, name], monkeypatch, capsys)
    assert (code, receipt["status"]) == (0, "completed"), receipt
    assert len(calls) == 1 and s.published(workspace / "results") == [s.TARGET]


def test_supplied_unittest_file_with_a_camel_case_test_counts(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-xi
    # angle: boundary
    workspace = s.build_workspace(tmp_path, s.CODER)
    s.put(workspace / s.SUPPLIED, CAMEL_CASE_TEST)
    _, code, receipt = _run_coder(deployed, workspace, [s.SUPPLIED], monkeypatch, capsys)
    assert (code, receipt["status"]) == (0, "completed"), receipt


def test_supplied_support_files_alone_are_refused(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = s.build_workspace(tmp_path, s.CODER)
    for name, text in SUPPORT.values():
        s.put(workspace / name, text)
    calls, code, receipt = _run_coder(
        deployed, workspace, [name for name, _ in SUPPORT.values()], monkeypatch, capsys)
    s.assert_refused(code, receipt, (2,))
    assert calls == [] and s.published(workspace / "results") == []


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("target", [
    "src/nul/x.py", "src/Con/x.py", "src/aux.data/x.py", "src/com1/x.py", "src/NUL.py",
    "src/shop/Aux.py",
])
def test_device_name_in_a_target_is_refused_and_leaves_no_folder(
    deployed, tmp_path, monkeypatch, capsys, role, target,
):
    # covers: DK-700a-5-xi
    # angle: boundary
    workspace = s.build_workspace(tmp_path, role)
    contents = None if role == s.WRITER else {target: s.code_text()}
    calls = s.fake_claude(monkeypatch, s.reply(role, contents))
    before = s.folders(workspace)

    code, receipt = s.cli_run(deployed, workspace, role, monkeypatch, capsys,
                              targets=[target], role_policy=ANYWHERE)

    s.assert_refused(code, receipt, (2,))
    assert calls == []
    assert s.folders(workspace) - before == set()


@pytest.mark.parametrize("part", ["nul", "CON", "Aux.d", "com1"])
def test_device_name_in_a_writer_proposal_is_refused_and_leaves_no_folder(
    deployed, tmp_path, monkeypatch, capsys, part,
):
    # covers: DK-700a-5-xi
    # angle: boundary
    workspace = s.build_workspace(tmp_path, s.WRITER)
    name = f"unit_tests/shop/{part}/test_a.py"
    s.fake_claude(monkeypatch, s.reply(s.WRITER, {name: s.sample_test()}))
    before = s.folders(workspace)

    code, receipt = s.cli_run(deployed, workspace, s.WRITER, monkeypatch, capsys)

    s.assert_refused(code, receipt, (4,))
    assert s.folders(workspace) - before == set()


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("entry", [None, False, "", {}], ids=["null", "false", "empty", "object"])
def test_mutates_entry_naming_no_surface_gives_no_write_right(
    deployed, tmp_path, monkeypatch, capsys, role, entry,
):
    # covers: DK-700a-5-vii
    # angle: discrimination
    workspace = s.build_workspace(tmp_path, role)
    calls = s.fake_claude(monkeypatch, s.reply(role))
    with s.catalog_fields(deployed, role, mutates=[entry]):
        code, receipt = s.cli_run(deployed, workspace, role, monkeypatch, capsys)
    s.assert_refused(code, receipt, (2,))
    assert calls == [] and s.published(workspace / "results") == []


@pytest.mark.parametrize("target", ["shop/tests.py", "integration_tests/helper.py"])
def test_coder_may_not_edit_a_test_file_by_these_names(
    deployed, tmp_path, monkeypatch, capsys, target,
):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = s.build_workspace(tmp_path, s.CODER)
    s.put(workspace / target, "def test_old():\n    assert True\n")
    s.fake_claude(monkeypatch, s.reply(s.CODER, {target: s.code_text()}))
    code, receipt = s.cli_run(deployed, workspace, s.CODER, monkeypatch, capsys,
                              targets=[target], role_policy=ANYWHERE)
    s.assert_refused(code, receipt, (2, 4))
    assert not (workspace / "results" / target).exists()
