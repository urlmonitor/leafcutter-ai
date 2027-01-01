"""DK-900d-1-xii: planning refuses a declared file the assigned producer may not write.

Build run gr-build-70158417 was planned with a .md and a .json for python-coder and refused at its
start. The run test goes through the installed technical planner with a fake Claude host; the
tables call the rule beside the start check of a build run. No model is called.
"""

from __future__ import annotations

import copy

import pytest

from kernel.graphs.build_run import preflight
from kernel.graphs.build_run.request import StageStop
from kernel.standalone_agent.families import build_demands
from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import (
    assert_completed, assert_refused,
)

A, B = st.L2_IDS
SOURCE = "src/shop/availability.py"
PAGE = "docs/reference/restock.md"
NEW_PAGE = "docs/how-to/restock.md"
SETTINGS = "config/shop.json"
PAGE_WAY = "a requirement of its own"
JSON_WAY = "a person enters it by hand before the build"


def _run(deployed, ws, edits, monkeypatch, capsys):
    """One run of the technical planner whose valid answer is changed per record id."""
    proposed = {name: copy.deepcopy(data)
                for name, data in checks.proposed_records(ws, st.ITPO).items()}
    for ac_id, edit in edits.items():
        edit(proposed[f"{ac_id}.yaml"])
    files = {name: real.dumped(data) for name, data in proposed.items()}
    code, receipt, _, _ = real.shop_call(deployed, ws, st.ITPO, files, monkeypatch, capsys)
    return code, receipt


def _declare(*entries):
    def edit(data):
        data["declared_files"] = [
            {"path": SOURCE, "state": "existing"},
            *({"path": path, "state": state} for path, state in entries)]
    return edit


def test_a_page_and_a_json_file_are_refused_by_name_with_the_way_out(
        deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900d-1-xii
    # angle: reachability
    ws = real.shop(tmp_path, st.ITPO)
    st.put(ws / PAGE, "# Restock\n")
    st.put(ws / SETTINGS, "{}\n")
    edits = {A: _declare((PAGE, "existing"), (SETTINGS, "existing")),
             B: _declare((NEW_PAGE, "to_be_created"))}

    code, receipt = _run(deployed, ws, edits, monkeypatch, capsys)

    assert_refused(code, receipt, 4, SETTINGS)
    for words in (A, B, PAGE, NEW_PAGE, PAGE_WAY, "after the build", JSON_WAY):
        assert words in receipt["error"], words
    assert SOURCE not in receipt["error"]


def test_declared_code_and_test_files_are_taken(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900d-1-xii
    # angle: discrimination
    ws = real.shop(tmp_path, st.ITPO)
    edit = _declare(("src/shop/restock.py", "to_be_created"),
                    ("unit_tests/shop/test_restock.py", "to_be_created"))

    assert_completed(*_run(deployed, ws, {A: edit}, monkeypatch, capsys))


def _record(agent, path):
    return {"assigned_agent": agent, "declared_files": [{"path": path}]}


def _start_refuses(workspace, agent, path):
    """Whether the start of a build run refuses the file of such a requirement."""
    source = "web/src/a.ts" if agent == "frontend-coder" else SOURCE
    record = {"assigned_agent": agent, "declared_files": [source, path]}
    try:
        preflight._targets(workspace, "PLT-100a-1", record)
    except StageStop:
        return True
    return False


PATHS = (
    "src/shop/a.py", "unit_tests/shop/test_a.py", "docs/reference/a.md", "README.md",
    "config/a.json", "config/a.yaml", "web/src/a.ts", "web/src/a.tsx", "web/src/a.css",
    "web/package.json", "src/a.js", ".leafcutter/scripts/a.py", "docs/acceptance-criteria/a.py",
    ".git/a.py", "src/../a.py", "src/a.py.", "web/.leafcutter/a.ts",
)


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("agent", ["python-coder", "frontend-coder"])
def test_planning_refuses_exactly_what_the_start_of_a_build_refuses(tmp_path, agent, path):
    # covers: DK-900d-1-xii
    # angle: criterion
    workspace = tmp_path.resolve()
    record = _record(agent, path)
    st.put(workspace / "src/shop/a.py", "x = 1\n")
    start = _start_refuses(workspace, agent, path)
    # A new file nobody may write (DK-900d-1-vi) is left to the later check of the start.
    later = not start and path.endswith("conftest.py")

    assert bool(build_demands.declared_faults(workspace, record)) is (start or later)


def test_the_rule_of_planning_and_of_the_start_is_one(tmp_path, monkeypatch):
    # covers: DK-900d-1-xii
    # angle: seam
    assert not _start_refuses(tmp_path, "python-coder", "src/shop/b.py")
    assert not build_demands.declared_faults(tmp_path, _record("python-coder", "src/shop/b.py"))

    monkeypatch.setattr(build_demands, "may_write", lambda *_: False)

    assert _start_refuses(tmp_path, "python-coder", "src/shop/b.py")
    assert build_demands.declared_faults(tmp_path, _record("python-coder", "src/shop/b.py"))


def test_a_web_requirement_is_held_to_the_files_of_its_own_producer(tmp_path):
    # covers: DK-900d-1-xii
    # angle: boundary
    for path in ("web/src/a.ts", "web/src/a.tsx", "web/src/a.css"):
        assert build_demands.declared_faults(tmp_path, _record("frontend-coder", path)) == []
    said = " ".join(build_demands.declared_faults(
        tmp_path, _record("frontend-coder", "web/package.json")))
    assert "web/package.json" in said and JSON_WAY in said
    assert build_demands.declared_faults(tmp_path, _record("frontend-coder", "src/a.py"))


@pytest.mark.parametrize("agent", [
    "how-to-author", "reference-author", "documentation-expert", "llm-expert", None])
def test_a_requirement_no_coder_builds_is_taken_as_before(tmp_path, agent):
    # covers: DK-900d-1-xii
    # angle: discrimination
    for path in ("config/a.json", "docs/architecture/a.md", "src/a.py"):
        assert build_demands.declared_faults(tmp_path, _record(agent, path)) == []


@pytest.mark.parametrize("path", [
    ".leafcutter/scripts/a.py", "docs/acceptance-criteria/a.py", "src/../a.py"])
def test_a_protected_file_of_the_right_kind_stays_refused(tmp_path, path):
    # covers: DK-900d-1-xii
    # angle: failure
    workspace = tmp_path.resolve()

    said = " ".join(build_demands.declared_faults(workspace, _record("python-coder", path)))

    assert path in said and "protected or not plainly written" in said
    assert _start_refuses(workspace, "python-coder", path)
