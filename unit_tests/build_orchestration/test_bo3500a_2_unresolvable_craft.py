"""
MODULE: unit_tests/build_orchestration/test_bo3500a_2_unresolvable_craft.py
GOAL: RED tests for BO-3500a-2 - a requirement naming a craft that is not in
      config/agent_registry.json agents[].id is refused as a defective
      declaration (reason_code unresolvable_craft, remedy fix-record).
CONTRACT (to implement in scripts/build_orchestration/_fl_producibility.py):
      compute_producibility_verdict(ac_ids, *, ac_root, registry_path=None)
      gains a ``registry_path`` keyword (default: the shipped
      config/agent_registry.json).  Each ``unproducible`` entry gains
      ``reason_code`` and ``remedy``; an assigned_agent absent from the
      registry yields reason_code "unresolvable_craft", remedy "fix-record",
      declared_producer verbatim.  A registered-but-off-roster craft yields a
      different reason_code/remedy (capability_gap / add-capability, BO-3500a-3).
      The fast_lane.py check_producibility CLI prints the same entries.
ARCHITECTURE: Fixtures go through yaml.safe_dump / json.dump (real serializers).
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from unit_tests.build_orchestration._bo3500a_1_support import (
    FAST_LANE_PY,
    MODULE_DIR,
    write_member,
)

UNKNOWN = "Pyhton-Coder"  # misspelling, deliberately mixed case


def _mods():
    if str(MODULE_DIR) not in sys.path:
        sys.path.insert(0, str(MODULE_DIR))
    import _fl_producibility  # noqa: PLC0415
    import fast_lane  # noqa: PLC0415

    return _fl_producibility, fast_lane


def _registry(tmp_path: Path, ids: list[str]) -> Path:
    path = tmp_path / "agent_registry.json"
    path.write_text(json.dumps({"agents": [{"id": i} for i in ids]}), encoding="utf-8")
    return path


def _digest(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*.yaml"))
    }


def _chain_store(tmp_path: Path, bad_craft: str = UNKNOWN) -> Path:
    """A -> B -> C by depends_on; only C declares the unrecognised craft."""
    ac_root = tmp_path / "acs"
    write_member(ac_root, "A-1", craft="python-coder", depends_on=["B-1"])
    write_member(ac_root, "B-1", craft="python-coder", depends_on=["C-1"])
    write_member(ac_root, "C-1", craft=bad_craft)
    return ac_root


def _resolved(fast_lane, ac_root: Path) -> list[str]:
    return fast_lane.resolve_connected_build_set("A-1", ac_root=ac_root)


def _entries(verdict: dict) -> list[dict]:
    return verdict["unproducible"]


def test_unresolvable_craft_stops_before_any_dispatch(tmp_path):
    # covers: BO-3500a-2
    # angle: discrimination
    """Unregistered name -> unresolvable_craft/fix-record entry; a gated
    dispatcher is never called. Control: a registered name dispatches."""
    prod, fast_lane = _mods()
    reg = _registry(tmp_path, ["python-coder", "test-writer"])
    ac_root = _chain_store(tmp_path)
    ids = _resolved(fast_lane, ac_root)
    assert set(ids) == {"A-1", "B-1", "C-1"}

    calls: list[str] = []

    def gated_dispatch(ids_, verdict):
        if not verdict["producible"]:
            return
        calls.extend(ids_)

    verdict = prod.compute_producibility_verdict(ids, ac_root=ac_root, registry_path=reg)
    gated_dispatch(ids, verdict)
    assert verdict["producible"] is False
    assert [e["ac_id"] for e in _entries(verdict)] == ["C-1"]
    assert _entries(verdict)[0].get("reason_code") == "unresolvable_craft"
    assert _entries(verdict)[0].get("remedy") == "fix-record"
    assert calls == []

    # Control row: the same craft registered -> producible-by-registry, dispatches.
    ok_reg = _registry(tmp_path, ["python-coder", "test-writer", UNKNOWN])
    verdict2 = prod.compute_producibility_verdict(ids, ac_root=ac_root, registry_path=ok_reg)
    assert all(e.get("reason_code") != "unresolvable_craft" for e in _entries(verdict2))


def test_report_quotes_the_unrecognised_name_and_the_ac_id(tmp_path):
    # covers: BO-3500a-2
    # angle: criterion
    """Entry carries ac_id and declared_producer verbatim (case preserved)."""
    prod, _ = _mods()
    reg = _registry(tmp_path, ["python-coder"])
    ac_root = tmp_path / "acs"
    write_member(ac_root, "X-1", craft=UNKNOWN)
    verdict = prod.compute_producibility_verdict(["X-1"], ac_root=ac_root, registry_path=reg)
    entry = _entries(verdict)[0]
    assert entry["ac_id"] == "X-1"
    assert entry["declared_producer"] == UNKNOWN
    assert entry.get("reason_code") == "unresolvable_craft"
    assert len(_entries(verdict)) == 1


def test_reason_code_separates_unresolvable_craft_from_capability_gap(tmp_path):
    # covers: BO-3500a-2
    # angle: seam
    """Both endings from one harness; a consumer branching on reason_code and
    remedy routes them differently (prose is not compared)."""
    prod, _ = _mods()
    reg = _registry(tmp_path, ["python-coder", "test-writer", "architecture-diagram-author"])
    ac_root = tmp_path / "acs"
    write_member(ac_root, "TYPO-1", craft="architecture-diagram-authr")
    write_member(ac_root, "GAP-1", craft="architecture-diagram-author")
    verdict = prod.compute_producibility_verdict(
        ["TYPO-1", "GAP-1"], ac_root=ac_root, registry_path=reg
    )

    def route(entry: dict) -> str:
        if entry.get("reason_code") == "unresolvable_craft" and entry.get("remedy") == "fix-record":
            return "edit-the-record"
        if entry.get("remedy") == "add-capability":
            return "wait-for-capability"
        return "unclassified"

    routed = {e["ac_id"]: route(e) for e in _entries(verdict)}
    assert routed == {"TYPO-1": "edit-the-record", "GAP-1": "wait-for-capability"}


def test_reachable_record_is_named_not_the_aimed_at_one(tmp_path):
    # covers: BO-3500a-2
    # angle: criterion
    """Aim at A; the defect is on C, reachable via depends_on: refusal names C."""
    prod, fast_lane = _mods()
    reg = _registry(tmp_path, ["python-coder", "test-writer"])
    ac_root = _chain_store(tmp_path)
    ids = _resolved(fast_lane, ac_root)
    verdict = prod.compute_producibility_verdict(ids, ac_root=ac_root, registry_path=reg)
    named = [e["ac_id"] for e in _entries(verdict) if e.get("reason_code") == "unresolvable_craft"]
    assert named == ["C-1"]
    assert "A-1" not in [e["ac_id"] for e in _entries(verdict)]


def test_resolution_source_is_the_agent_registry(tmp_path):
    # covers: BO-3500a-2
    # angle: seam
    """Adding the id to the fixture registry makes the same record resolve."""
    prod, _ = _mods()
    ac_root = tmp_path / "acs"
    write_member(ac_root, "X-1", craft="made-up-craft")
    before = prod.compute_producibility_verdict(
        ["X-1"], ac_root=ac_root, registry_path=_registry(tmp_path, ["python-coder"])
    )
    assert [e.get("reason_code") for e in _entries(before)] == ["unresolvable_craft"]
    after = prod.compute_producibility_verdict(
        ["X-1"], ac_root=ac_root,
        registry_path=_registry(tmp_path, ["python-coder", "made-up-craft"]),
    )
    assert all(e.get("reason_code") != "unresolvable_craft" for e in _entries(after))


def test_store_byte_identical_after_defective_declaration_refusal(tmp_path):
    # covers: BO-3500a-2
    # angle: real_artifact
    """Hash every member YAML before/after a refusing verdict; all unchanged."""
    prod, fast_lane = _mods()
    reg = _registry(tmp_path, ["python-coder", "test-writer"])
    ac_root = _chain_store(tmp_path)
    ids = _resolved(fast_lane, ac_root)
    before = _digest(ac_root)
    assert len(before) == 3
    verdict = prod.compute_producibility_verdict(ids, ac_root=ac_root, registry_path=reg)
    assert [e.get("reason_code") for e in _entries(verdict)] == ["unresolvable_craft"]
    assert _digest(ac_root) == before


def test_check_producibility_cli_prints_unresolvable_craft_refusal(tmp_path):
    # covers: BO-3500a-2
    # angle: reachability
    """Real subprocess over a store whose reachable member C names an
    unregistered craft (not in the shipped config/agent_registry.json)."""
    _, fast_lane = _mods()
    ac_root = _chain_store(tmp_path)
    ids = _resolved(fast_lane, ac_root)
    proc = subprocess.run(
        [sys.executable, str(FAST_LANE_PY), "check_producibility",
         "--ac-ids", ",".join(ids), "--ac-root", str(ac_root)],
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode != 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["producible"] is False
    entry = out["unproducible"][0]
    assert entry["ac_id"] == "C-1"
    assert entry["declared_producer"] == UNKNOWN
    assert entry["reason_code"] == "unresolvable_craft"
    assert entry["remedy"] == "fix-record"


@pytest.mark.parametrize("craft", ["python-coder"])
def test_registered_on_roster_craft_is_not_flagged_control(tmp_path, craft):
    # covers: BO-3500a-2
    # angle: boundary
    """Control: registered, on-roster craft produces no entry at all."""
    prod, _ = _mods()
    ac_root = tmp_path / "acs"
    write_member(ac_root, "OK-1", craft=craft)
    verdict = prod.compute_producibility_verdict(
        ["OK-1"], ac_root=ac_root, registry_path=_registry(tmp_path, ["python-coder"])
    )
    assert verdict == {"producible": True, "unproducible": []}
