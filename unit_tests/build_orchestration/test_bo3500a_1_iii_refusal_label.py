"""
MODULE: unit_tests/build_orchestration/test_bo3500a_1_iii_refusal_label.py
GOAL: RED tests for BO-3500a-1-iii: the dispatch plan's refusal names the right
      fix. A registered off-roster craft is a capability gap (add-capability);
      an unknown name is a record to fix (fix-record).
CONTRACT: compute_dispatch_plan / execute_dispatch_plan accept
      ``registry_path=None`` (agent registry JSON, default config/agent_registry.json);
      the refusal dict gains ``"remedy"``.
"""
from __future__ import annotations

import json

from unit_tests.build_orchestration._bo3500a_1_support import (
    RecordingDispatcher,
    import_plan_module,
    make_roster,
    run_cli,
    write_member,
)

CODE_ROSTER = ["python-coder", "test-writer"]


def _write_registry(directory, ids):
    """A registry file in the format _registered_agent_ids reads (json.dump)."""
    path = directory / "agent_registry.json"
    path.write_text(json.dumps({"agents": [{"id": i} for i in ids]}), encoding="utf-8")
    return path


def test_dispatch_plan_refusal_capability_gap_for_registered_offroster_craft(tmp_path):
    # covers: BO-3500a-1-iii
    # angle: discrimination
    """A craft in the registry but off the roster refuses as capability_gap /
    add-capability and dispatches nothing. The craft name exists only in the tmp
    registry (not the shipped one), so a fix that ignores registry_path fails."""
    craft = "tmp-registry-only-craft"
    ac_root = tmp_path / "acs"
    work = tmp_path / "work"
    work.mkdir()
    write_member(ac_root, "X-0", craft="python-coder")
    write_member(ac_root, "X-1", craft=craft, depends_on=["X-0"])
    registry = _write_registry(tmp_path, [craft, "python-coder"])
    mod = import_plan_module()

    plan = mod.compute_dispatch_plan(
        ["X-0", "X-1"], ac_root=ac_root, roster=make_roster(CODE_ROSTER),
        registry_path=registry,
    )
    assert plan["refused"] is True
    assert plan["refusal"]["ac_id"] == "X-1"
    assert plan["refusal"]["declared_producer"] == craft
    assert plan["refusal"]["reason_code"] == "capability_gap"
    assert plan["refusal"]["remedy"] == "add-capability"

    disp = RecordingDispatcher(ac_root)
    res = mod.execute_dispatch_plan(
        ["X-0", "X-1"], ac_root=ac_root, roster=make_roster(CODE_ROSTER),
        dispatcher=disp, work_tree=work, registry_path=registry,
    )
    assert res["refused"] is True
    assert res["refusal"]["reason_code"] == "capability_gap"
    assert disp.calls == []  # no member dispatched, not even the on-roster one


def test_dispatch_plan_refusal_unresolvable_for_unregistered_craft(tmp_path):
    # covers: BO-3500a-1-iii
    # angle: discrimination
    """A name absent from registry and roster refuses as unresolvable_craft /
    fix-record. Control: the same registry labels its own registered craft
    capability_gap, so the two labels differ for a reason (registry membership)."""
    ac_root = tmp_path / "acs"
    write_member(ac_root, "U-1", craft="no-such-craft")
    registry = _write_registry(tmp_path, ["some-registered-craft", "python-coder"])
    mod = import_plan_module()

    plan = mod.compute_dispatch_plan(
        ["U-1"], ac_root=ac_root, roster=make_roster(CODE_ROSTER),
        registry_path=registry,
    )
    assert plan["refused"] is True
    assert plan["refusal"]["declared_producer"] == "no-such-craft"
    assert plan["refusal"]["reason_code"] == "unresolvable_craft"
    assert plan["refusal"]["remedy"] == "fix-record"

    control_root = tmp_path / "control_acs"
    write_member(control_root, "C-1", craft="some-registered-craft")
    control = mod.compute_dispatch_plan(
        ["C-1"], ac_root=control_root, roster=make_roster(CODE_ROSTER),
        registry_path=registry,
    )
    assert control["refusal"]["reason_code"] == "capability_gap"
    assert control["refusal"]["remedy"] == "add-capability"


def test_dispatch_plan_cli_labels_registered_offroster_craft_capability_gap(tmp_path):
    # covers: BO-3500a-1-iii
    # angle: reachability
    """Real subprocess, shipped registry and roster: documentation-expert is
    registered but not on the roster -> non-zero exit, capability_gap."""
    ac_root = tmp_path / "acs"
    write_member(ac_root, "D-1", craft="documentation-expert")

    proc = run_cli(["D-1"], ac_root)

    assert proc.returncode != 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["refused"] is True
    assert out["refusal"]["declared_producer"] == "documentation-expert"
    assert out["refusal"]["reason_code"] == "capability_gap"
    assert out["refusal"]["remedy"] == "add-capability"
