"""
MODULE: unit_tests/build_orchestration/test_bo3500a_1_i_ii_refusal_default.py
GOAL: RED tests for BO-3500a-1-i (no substitution) and BO-3500a-1-ii (default
      routing visibly marked). Contract: see _bo3500a_1_support.py.
"""
from __future__ import annotations

import json
import sys

import pytest
import yaml
from unit_tests.build_orchestration._bo3500a_1_support import (
    MODULE_DIR,
    RecordingDispatcher,
    import_plan_module,
    make_roster,
    run_cli,
    sha,
    write_member,
    write_roster_file,
)

CODE_ROSTER = ["python-coder", "test-writer"]


@pytest.fixture
def offroster(tmp_path):
    ac_root = tmp_path / "acs"
    work = tmp_path / "work"
    work.mkdir()
    path = write_member(ac_root, "X-1", craft="architecture-diagram-author",
                        artifact="out/diagram.md")
    return ac_root, work, path


def _refuse(mod, ac_root, work, publish=None):
    disp = RecordingDispatcher(ac_root)
    res = mod.execute_dispatch_plan(
        ["X-1"], ac_root=ac_root, roster=make_roster(CODE_ROSTER),
        dispatcher=disp, work_tree=work, publish=publish,
    )
    return disp, res


# ---------------------------------------------------------------- BO-3500a-1-i

def test_member_with_unavailable_craft_is_not_dispatched_to_any_other_craft(tmp_path):
    # covers: BO-3500a-1-i
    # angle: discrimination
    """Off-roster craft: dispatcher called for no member (even on-roster siblings);
    no fallback to python-coder/test-writer. Control: an on-roster set dispatches."""
    ac_root = tmp_path / "acs"
    work = tmp_path / "work"
    work.mkdir()
    write_member(ac_root, "X-0", craft="python-coder")
    write_member(ac_root, "X-1", craft="architecture-diagram-author", depends_on=["X-0"])

    # Reach the existing gate first: today's producibility verdict already
    # flags X-1 (this keeps the red an assertion-shaped one on existing code).
    if str(MODULE_DIR) not in sys.path:
        sys.path.insert(0, str(MODULE_DIR))
    from _fl_producibility import compute_producibility_verdict  # noqa: PLC0415

    verdict = compute_producibility_verdict(["X-0", "X-1"], ac_root=ac_root)
    assert [e["ac_id"] for e in verdict["unproducible"]] == ["X-1"]

    try:
        mod = import_plan_module()
    except ImportError:
        mod = None
    assert mod is not None, "scripts/build_orchestration/_fl_dispatch_plan.py must exist"

    disp = RecordingDispatcher(ac_root)
    res = mod.execute_dispatch_plan(
        ["X-0", "X-1"], ac_root=ac_root, roster=make_roster(CODE_ROSTER),
        dispatcher=disp, work_tree=work,
    )
    assert res["refused"] is True
    assert disp.calls == []  # no member at all, not even the on-roster one
    assert res["refusal"]["ac_id"] == "X-1"
    assert res["refusal"]["declared_producer"] == "architecture-diagram-author"

    # The same gate through the lane's real entry point (fast_lane.py
    # dispatch_plan): the refusal must reach the CLI, exit 1, name X-1.
    proc = run_cli(["X-0", "X-1"], ac_root,
                   write_roster_file(tmp_path, make_roster(CODE_ROSTER)))
    assert proc.returncode == 1, proc.stderr
    cli_out = json.loads(proc.stdout)
    assert cli_out["refused"] is True
    assert cli_out["refusal"]["ac_id"] == "X-1"

    # Control row: same set with the craft on the roster dispatches normally.
    ok = RecordingDispatcher(ac_root)
    res2 = mod.execute_dispatch_plan(
        ["X-0", "X-1"], ac_root=ac_root,
        roster=make_roster([*CODE_ROSTER, "architecture-diagram-author"]),
        dispatcher=ok, work_tree=work,
    )
    assert res2["refused"] is False
    assert ok.calls == [("X-0", "python-coder"), ("X-1", "architecture-diagram-author")]


def test_no_artifact_written_on_behalf_of_unavailable_craft(offroster):
    # covers: BO-3500a-1-i
    # angle: real_artifact
    """After refusal the declared output path does not exist and the tree is empty."""
    ac_root, work, _ = offroster
    mod = import_plan_module()
    _refuse(mod, ac_root, work)
    assert not (work / "out" / "diagram.md").exists()
    assert list(work.rglob("*")) == []


def test_member_yaml_byte_identical_after_refusal(offroster):
    # covers: BO-3500a-1-i
    # angle: real_artifact
    """One hash comparison: no done flip, no in-progress marker, no rewrite."""
    ac_root, work, path = offroster
    mod = import_plan_module()
    before = sha(path)
    _refuse(mod, ac_root, work)
    assert sha(path) == before


def test_declared_craft_is_never_rewritten_to_an_available_one(tmp_path):
    # covers: BO-3500a-1-i
    # angle: failure
    """assigned_agent keeps its exact spelling, including case."""
    ac_root = tmp_path / "acs"
    work = tmp_path / "work"
    work.mkdir()
    path = write_member(ac_root, "X-1", craft="Architecture-Diagram-Author")
    mod = import_plan_module()
    _refuse(mod, ac_root, work)
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert record["assigned_agent"] == "Architecture-Diagram-Author"


def test_ending_is_the_refusal_and_no_publish_callable_runs(offroster):
    # covers: BO-3500a-1-i
    # angle: criterion
    """Result is the refusal report only; publish never invoked."""
    ac_root, work, _ = offroster
    mod = import_plan_module()
    published: list = []
    _, res = _refuse(mod, ac_root, work, publish=lambda *a, **k: published.append(a))
    assert set(res) == {"refused", "refusal"}
    assert res["refused"] is True
    # remedy added by BO-3500a-1-iii (the refusal names its fix)
    assert set(res["refusal"]) == {"ac_id", "declared_producer", "reason_code", "remedy"}
    assert res["refusal"]["reason_code"] in {"unresolvable_craft", "capability_gap"}
    assert published == []


def test_cli_refuses_offroster_member_without_dispatch_or_writes(offroster, tmp_path):
    # covers: BO-3500a-1-i
    # angle: reachability
    """Real subprocess: refusal JSON, non-zero exit, store byte-identical."""
    ac_root, _, path = offroster
    roster_path = write_roster_file(tmp_path, make_roster(CODE_ROSTER))
    before = sha(path)
    proc = run_cli(["X-1"], ac_root, roster_path)
    assert proc.returncode != 0
    out = json.loads(proc.stdout)
    assert out["refused"] is True
    assert out["refusal"]["ac_id"] == "X-1"
    assert out["refusal"]["declared_producer"] == "architecture-diagram-author"
    assert sha(path) == before


# --------------------------------------------------------------- BO-3500a-1-ii

def test_undeclared_member_routes_to_the_default_and_run_proceeds(tmp_path):
    # covers: BO-3500a-1-ii
    # angle: criterion
    """assigned_agent omitted -> default craft dispatched; normal ending."""
    ac_root = tmp_path / "acs"
    work = tmp_path / "work"
    work.mkdir()
    write_member(ac_root, "U-1")  # key omitted
    mod = import_plan_module()
    disp = RecordingDispatcher(ac_root)
    res = mod.execute_dispatch_plan(
        ["U-1"], ac_root=ac_root, roster=make_roster(CODE_ROSTER),
        dispatcher=disp, work_tree=work,
    )
    assert res["refused"] is False
    assert "refusal" not in res
    assert disp.calls == [("U-1", "python-coder")]


def test_run_account_records_routed_by_default(tmp_path):
    # covers: BO-3500a-1-ii
    # angle: criterion
    """Account entry for the undeclared member carries source == 'default'."""
    ac_root = tmp_path / "acs"
    work = tmp_path / "work"
    work.mkdir()
    write_member(ac_root, "U-1")
    mod = import_plan_module()
    res = mod.execute_dispatch_plan(
        ["U-1"], ac_root=ac_root, roster=make_roster(CODE_ROSTER),
        dispatcher=RecordingDispatcher(ac_root), work_tree=work,
    )
    assert [e["source"] for e in res["account"]] == ["default"]


def test_declared_and_undeclared_members_routing_to_the_same_craft_remain_distinguishable(tmp_path):
    # covers: BO-3500a-1-ii
    # angle: seam
    """Same craft, different source; a consumer branching on source separates them."""
    ac_root = tmp_path / "acs"
    work = tmp_path / "work"
    work.mkdir()
    write_member(ac_root, "D-1", craft="python-coder")
    write_member(ac_root, "D-2")
    mod = import_plan_module()
    res = mod.execute_dispatch_plan(
        ["D-1", "D-2"], ac_root=ac_root, roster=make_roster(CODE_ROSTER),
        dispatcher=RecordingDispatcher(ac_root), work_tree=work,
    )
    by_id = {e["ac_id"]: e for e in res["account"]}
    assert by_id["D-1"]["craft"] == by_id["D-2"]["craft"] == "python-coder"
    assert by_id["D-1"]["source"] != by_id["D-2"]["source"]
    defaulted = [e["ac_id"] for e in res["account"] if e["source"] == "default"]
    declared = [e["ac_id"] for e in res["account"] if e["source"] == "declared"]
    assert defaulted == ["D-2"]
    assert declared == ["D-1"]


def test_default_craft_read_from_one_configured_place(tmp_path):
    # covers: BO-3500a-1-ii
    # angle: seam
    """Changing roster['default_producer'] changes every undeclared member's routing."""
    ac_root = tmp_path / "acs"
    write_member(ac_root, "U-1")
    write_member(ac_root, "U-2")
    mod = import_plan_module()
    for default in ("python-coder", "test-writer"):
        plan = mod.compute_dispatch_plan(
            ["U-1", "U-2"], ac_root=ac_root, roster=make_roster(CODE_ROSTER, default=default),
        )
        assert plan["default_producer"] == default
        assert [m["craft"] for m in plan["members"]] == [default, default]
        assert [m["source"] for m in plan["members"]] == ["default", "default"]


def test_cli_marks_undeclared_member_as_default_in_json(tmp_path):
    # covers: BO-3500a-1-ii
    # angle: reachability
    """Real subprocess: undeclared -> source default; declared -> source declared."""
    ac_root = tmp_path / "acs"
    write_member(ac_root, "U-1")
    write_member(ac_root, "D-1", craft="python-coder")
    roster_path = write_roster_file(tmp_path, make_roster(CODE_ROSTER))
    proc = run_cli(["U-1", "D-1"], ac_root, roster_path)
    assert proc.returncode == 0, proc.stderr
    members = json.loads(proc.stdout)["members"]
    assert members == [
        {"ac_id": "U-1", "craft": "python-coder", "source": "default"},
        {"ac_id": "D-1", "craft": "python-coder", "source": "declared"},
    ]
