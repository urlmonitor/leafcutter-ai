"""DK-900d-1-vi: planning refuses a requirement that needs a file no author of a build may write.

The run tests go through the installed planning roles with a fake Claude host; the tables call the
rule directly. No model is called.
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from kernel.standalone_agent.families import build_demands
from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import (
    assert_completed, assert_refused,
)

A, B = st.L2_IDS
FOLDER = "unit_tests/shop"
OWN_FILE = "put its content into the test file"
OTHER_FOLDER = "choose a folder whose name does not mark it as one for tests"


def _run(deployed, ws, role, edits, monkeypatch, capsys):
    """One run of a role whose valid answer is changed per record id."""
    # The helper hands every record the same lists: copy them, so an edit reaches one record.
    proposed = {name: copy.deepcopy(data)
                for name, data in checks.proposed_records(ws, role).items()}
    for ac_id, edit in edits.items():
        edit(proposed[f"{ac_id}.yaml"])
    files = {name: real.dumped(data) for name, data in proposed.items()}
    code, receipt, _, _ = real.shop_call(deployed, ws, role, files, monkeypatch, capsys)
    return code, receipt


def _describe(text):
    return lambda data: data["test_spec"][0].update(description=text)


def _declare(*paths):
    def edit(data):
        data["declared_files"] = [
            {"path": "src/shop/availability.py", "state": "existing"},
            *({"path": path, "state": "to_be_created"} for path in paths)]
    return edit


def test_a_design_asking_for_an_init_file_and_a_conftest_is_refused_with_the_way_out(
        deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900d-1-vi
    # angle: reachability
    ws = real.shop(tmp_path, st.DESIGNER)
    wish = _describe("New file test_restock.py, beside it an __init__.py and a conftest.py.")

    code, receipt = _run(deployed, ws, st.DESIGNER, {A: wish}, monkeypatch, capsys)

    assert_refused(code, receipt, 4, f"{FOLDER}/__init__.py")
    for words in (A, f"{FOLDER}/conftest.py", OWN_FILE):
        assert words in receipt["error"], words
    assert B not in receipt["error"]


def test_a_declared_new_file_nobody_may_write_is_refused_with_the_way_out(
        deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900d-1-vi
    # angle: criterion
    ws = real.shop(tmp_path, st.ITPO)
    edits = {A: _declare("src/shop/restock_tests/__init__.py", f"{FOLDER}/_helper.py"),
             B: _declare("src/shop/test_mode.py")}

    code, receipt = _run(deployed, ws, st.ITPO, edits, monkeypatch, capsys)

    assert_refused(code, receipt, 4, "src/shop/restock_tests/__init__.py")
    for words in (A, B, OTHER_FOLDER, f"{FOLDER}/_helper.py", OWN_FILE,
                  "src/shop/test_mode.py", "choose another file name"):
        assert words in receipt["error"], words


@pytest.mark.parametrize("role, edit", [
    (st.ITPO, _declare("src/shop/restock.py", f"{FOLDER}/test_restock.py",
                       f"{FOLDER}/test_existing.py")),
    (st.DESIGNER, _describe(f"New file {FOLDER}/test_restock.py, beside test_existing.py.")),
], ids=["planner", "designer"])
def test_a_requirement_the_authors_can_build_is_taken(
        deployed, tmp_path, monkeypatch, capsys, role, edit):
    # covers: DK-900d-1-vi
    # angle: discrimination
    ws = real.shop(tmp_path, role)

    assert_completed(*_run(deployed, ws, role, {A: edit}, monkeypatch, capsys))


def _record(**changes):
    return {"assigned_agent": "python-coder", "declared_files": [], "test_spec": [], **changes}


def _design(description, target_dir="tests/kernel/run/", **more):
    return {"test_spec": [{"name": "test_a", "target_dir": target_dir,
                           "description": description, **more}]}


@pytest.mark.parametrize("wording, asked", [
    ("beside it an __init__.py and a conftest.py", ["__init__.py", "conftest.py"]),
    ("New file _support.py with the store", ["_support.py"]),
    ("New files test_a.py, and new helper _cli.py", ["_cli.py"]),
    ("a new _driver.py starts it", ["_driver.py"]),
    ("New folder run/: __init__.py, conftest.py, _support.py",
     ["__init__.py", "conftest.py", "_support.py"]),
    ("a new run/_worker.py", ["_worker.py"]),
])
def test_the_usual_wordings_of_a_wish_for_a_support_file_are_read(tmp_path, wording, asked):
    # covers: DK-900d-1-vi
    # angle: criterion
    said = " ".join(build_demands.design_faults(tmp_path, _record(**_design(wording))))

    for name in asked:
        assert f"tests/kernel/run/{name} (test design, test_a)" in said


@pytest.mark.parametrize("wording", [
    "", "New file tests/kernel/run/test_a.py", "with the fixtures of conftest.py",
    "Uses _support.py; a new test in it", "like __init__.py of the shop",
])
def test_a_file_only_talked_about_is_no_wish(tmp_path, wording):
    # covers: DK-900d-1-vi
    # angle: boundary
    assert build_demands.design_faults(tmp_path, _record(**_design(wording))) == []


def test_an_existing_file_is_never_refused(tmp_path):
    # covers: DK-900d-1-vi
    # angle: boundary
    paths = ("tests/kernel/run/conftest.py", "tests/kernel/run/_support.py",
             "src/more_tests/a.py", "scripts/test_old.py")
    record = _record(declared_files=[{"path": path} for path in paths],
                     test_spec=[*_design("beside it a conftest.py")["test_spec"],
                                *_design("in the old file", "scripts/")["test_spec"]])
    assert build_demands.declared_faults(tmp_path, record)
    assert build_demands.design_faults(tmp_path, record)

    for path in paths:
        st.put(tmp_path / path, "x = 1\n")

    assert build_demands.declared_faults(tmp_path, record) == []
    assert build_demands.design_faults(tmp_path, record) == []


@pytest.mark.parametrize("folder, refused", [
    ("scripts/", True), ("web/__tests__/", True), ("src/more_tests/", True),
    ("tests/", False), ("unit_tests/a/b", False), ("src/test/", False),
])
def test_a_python_design_names_a_folder_the_test_writer_may_write_in(tmp_path, folder, refused):
    # covers: DK-900d-1-vi
    # angle: boundary
    faults = build_demands.design_faults(tmp_path, _record(**_design("", folder)))

    assert bool(faults) is refused
    assert all("name a folder" in fault and folder in fault for fault in faults)


@pytest.mark.parametrize("path, refused", [
    ("web/__tests__/a.test.ts", False), ("web/src/a.ts", False), ("web/src/a.test.tsx", False),
    ("web/__tests__/helper.ts", True), ("web/__mocks__/a.ts", True), ("web/vitest.setup.ts", True),
])
def test_a_web_requirement_is_judged_by_the_rule_of_its_authors(tmp_path, path, refused):
    # covers: DK-900d-1-vi
    # angle: boundary
    record = _record(assigned_agent="frontend-coder", declared_files=[path],
                     **_design("", "web/__tests__/"))

    assert bool(build_demands.declared_faults(tmp_path, record)) is refused
    assert build_demands.design_faults(tmp_path, record) == []


@pytest.mark.parametrize("agent", ["how-to-author", "llm-expert", None])
def test_a_requirement_the_two_authors_do_not_build_is_not_judged(tmp_path, agent):
    # covers: DK-900d-1-vi
    # angle: discrimination
    record = _record(assigned_agent=agent, declared_files=["tests/conftest.py"],
                     **_design("beside it a conftest.py"))

    assert build_demands.declared_faults(tmp_path, record) == []
    assert build_demands.design_faults(tmp_path, record) == []


def test_the_module_of_the_rule_is_installed(deployed):
    # covers: DK-900d-1-vi
    # angle: reachability
    source = Path(build_demands.__file__)
    installed = list(deployed.rglob("build_demands.py"))

    assert installed
    assert all(path.read_bytes().replace(b"\r\n", b"\n")
               == source.read_bytes().replace(b"\r\n", b"\n") for path in installed)
