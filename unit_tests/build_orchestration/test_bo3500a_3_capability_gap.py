"""
MODULE: unit_tests/build_orchestration/test_bo3500a_3_capability_gap.py
GOAL: RED tests for BO-3500a-3 - a craft that exists in config/agent_registry.json
      but is absent from THIS run's roster is reported as a capability gap
      (reason_code capability_gap, remedy add-capability), judged against the
      run's own roster rather than the literal _ROSTER_BUILD_AGENTS frozenset.
CONTRACT (to implement):
      _fl_producibility.compute_producibility_verdict(ac_ids, *, ac_root,
          registry_path=None, roster=None)
          ``roster`` is a roster dict in load_roster() shape
          ({"producers": [{"id": ...}, ...], "default_producer": ...}); None
          means load_roster() (config/fast_lane_roster.json).  A craft is
          available iff the roster contains it.  A capability_gap entry
          carries {ac_id, declared_producer, roster: [craft ids], reason_code,
          remedy}.
      fast_lane.py roster [--roster <json>] prints {"crafts": [ids]} as JSON,
          exit 0, without building or writing anything.
ARCHITECTURE: Fixtures go through yaml.safe_dump / json.dump (real serializers).
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from unit_tests.build_orchestration._bo3500a_1_support import (
    FAST_LANE_PY,
    MODULE_DIR,
    make_roster,
    write_member,
    write_roster_file,
)

DOC_CRAFT = "documentation-expert"
BASE = ["python-coder", "test-writer"]


def _prod():
    if str(MODULE_DIR) not in sys.path:
        sys.path.insert(0, str(MODULE_DIR))
    import _fl_producibility  # noqa: PLC0415

    return _fl_producibility


def _registry(tmp_path: Path, ids: list[str]) -> Path:
    path = tmp_path / "agent_registry.json"
    path.write_text(json.dumps({"agents": [{"id": i} for i in ids]}), encoding="utf-8")
    return path


def _digest(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*.yaml"))
    }


def _store(tmp_path: Path, craft: str = DOC_CRAFT) -> Path:
    """OK-1 (python-coder) depends on DOC-1 which declares *craft*."""
    ac_root = tmp_path / "acs"
    write_member(ac_root, "OK-1", craft="python-coder", depends_on=["DOC-1"])
    write_member(ac_root, "DOC-1", craft=craft)
    return ac_root


def _verdict(ac_root: Path, reg: Path, crafts: list[str], ids=("OK-1", "DOC-1")) -> dict:
    return _prod().compute_producibility_verdict(
        list(ids), ac_root=ac_root, registry_path=reg, roster=make_roster(crafts)
    )


def test_capability_gap_reported_when_roster_lacks_the_declared_craft(tmp_path):
    # covers: BO-3500a-3
    # angle: discrimination
    """Registered craft, run roster without it -> capability_gap naming the
    member, the craft and the roster; the gated dispatcher is never called.
    Control: python-coder member is not flagged."""
    reg = _registry(tmp_path, [*BASE, DOC_CRAFT])
    ac_root = _store(tmp_path)
    verdict = _verdict(ac_root, reg, BASE)

    calls: list[str] = []
    if verdict["producible"]:
        calls.extend(["OK-1", "DOC-1"])

    assert verdict["producible"] is False
    entries = verdict["unproducible"]
    assert [e["ac_id"] for e in entries] == ["DOC-1"]
    entry = entries[0]
    assert entry["reason_code"] == "capability_gap"
    assert entry["declared_producer"] == DOC_CRAFT
    assert entry["remedy"] == "add-capability"
    assert sorted(entry["roster"]) == sorted(BASE)
    assert calls == []


def test_same_store_builds_once_the_roster_gains_the_craft(tmp_path):
    # covers: BO-3500a-3
    # angle: seam
    """Identical store and registry, only the roster differs: refusal, then
    success, with the record bytes unchanged between the two runs."""
    reg = _registry(tmp_path, [*BASE, DOC_CRAFT])
    ac_root = _store(tmp_path)
    before = _digest(ac_root)

    refused = _verdict(ac_root, reg, BASE)
    assert [e["reason_code"] for e in refused["unproducible"]] == ["capability_gap"]

    built = _verdict(ac_root, reg, [*BASE, DOC_CRAFT])
    assert built == {"producible": True, "unproducible": []}
    assert _digest(ac_root) == before


def test_verdict_holds_for_a_craft_name_never_seen_before(tmp_path):
    # covers: BO-3500a-3
    # angle: boundary
    """A novel craft id present in registry, record and roster is producible;
    removing it from the roster alone flips it to capability_gap."""
    novel = "zz-novel-craft-4172"
    reg = _registry(tmp_path, [*BASE, novel])
    ac_root = _store(tmp_path, craft=novel)

    ok = _verdict(ac_root, reg, [*BASE, novel])
    assert ok == {"producible": True, "unproducible": []}

    gap = _verdict(ac_root, reg, BASE)
    assert [(e["ac_id"], e["declared_producer"], e["reason_code"]) for e in gap["unproducible"]] == [
        ("DOC-1", novel, "capability_gap")
    ]


def test_run_reports_its_roster_without_building(tmp_path):
    # covers: BO-3500a-3
    # angle: reachability
    """Real subprocess of the fast_lane.py roster subcommand: crafts equal the
    configured roster, store untouched, nothing else written."""
    crafts = [*BASE, DOC_CRAFT]
    roster_file = write_roster_file(tmp_path, make_roster(crafts))
    ac_root = _store(tmp_path)
    before = _digest(ac_root)
    files_before = sorted(str(p) for p in tmp_path.rglob("*"))

    proc = subprocess.run(
        [sys.executable, str(FAST_LANE_PY), "roster", "--roster", str(roster_file)],
        capture_output=True, text=True, timeout=60, cwd=str(tmp_path),
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert sorted(out["crafts"]) == sorted(crafts)
    assert _digest(ac_root) == before
    assert sorted(str(p) for p in tmp_path.rglob("*")) == files_before

    # Consumed: an operator reading the roster can predict the gap.
    reg = _registry(tmp_path, crafts)
    gap_expected = DOC_CRAFT not in BASE
    verdict = _verdict(ac_root, reg, BASE)
    assert (not verdict["producible"]) is gap_expected


def test_capability_gap_carries_the_add_capability_remedy(tmp_path):
    # covers: BO-3500a-3
    # angle: seam
    """A consumer branching on reason_code/remedy routes capability_gap
    differently from BO-3500a-2's unresolvable_craft / fix-record."""
    reg = _registry(tmp_path, [*BASE, DOC_CRAFT])
    ac_root = tmp_path / "acs"
    write_member(ac_root, "GAP-1", craft=DOC_CRAFT)
    write_member(ac_root, "TYPO-1", craft="documentaton-expert")
    verdict = _prod().compute_producibility_verdict(
        ["GAP-1", "TYPO-1"], ac_root=ac_root, registry_path=reg, roster=make_roster(BASE)
    )

    def route(entry: dict) -> str:
        if entry.get("reason_code") == "unresolvable_craft" and entry.get("remedy") == "fix-record":
            return "edit-the-record"
        if entry.get("reason_code") == "capability_gap" and entry.get("remedy") == "add-capability":
            return "wait-for-capability"
        return "unclassified"

    routed = {e["ac_id"]: route(e) for e in verdict["unproducible"]}
    assert routed == {"GAP-1": "wait-for-capability", "TYPO-1": "edit-the-record"}


def test_store_byte_identical_after_capability_gap_refusal(tmp_path):
    # covers: BO-3500a-3
    # angle: real_artifact
    """Hash every member YAML before/after a refusing verdict; all unchanged."""
    reg = _registry(tmp_path, [*BASE, DOC_CRAFT])
    ac_root = _store(tmp_path)
    before = _digest(ac_root)
    assert len(before) == 2
    verdict = _verdict(ac_root, reg, BASE)
    assert [e["reason_code"] for e in verdict["unproducible"]] == ["capability_gap"]
    assert _digest(ac_root) == before
