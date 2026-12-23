"""RED tests for BO-3500d-2-i -- a requirement the report cannot classify.

Target contract: a record whose declaration is MALFORMED (a non-string
``assigned_agent``, a non-boolean ``test_required``) is counted as unbuildable
under ``reason_code: unclassifiable``, never as buildable, never dropped, and its
group lists ``ac_ids`` individually. An ABSENT declaration is not unclassifiable:
it is buildable by the standing default.

Fixtures come from ``yaml.safe_dump`` (see ``_bo3500d2_support``).
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

_SUPPORT_PATH = Path(__file__).resolve().parent / "_bo3500d2_support.py"
_spec = importlib.util.spec_from_file_location("_bo3500d2_support", _SUPPORT_PATH)
assert _spec is not None and _spec.loader is not None
G = importlib.util.module_from_spec(_spec)
sys.modules["_bo3500d2_support"] = G
_spec.loader.exec_module(G)
S = G.S

MALFORMED_IDS = {"UNC-M1", "UNC-M2", "UNC-M3"}
# not-yet-done: 2 python-coder + 2 undeclared (buildable 4); 1 sql-coder (capability_gap);
# 3 malformed. Backlog 8, buildable 4, unbuildable 4. One done malformed record is a control.


def _store(tmp_path: Path) -> Path:
    root = G.new_root(tmp_path)
    for i in range(2):
        G.put(root, f"UNC-PC{i}", assigned_agent="python-coder")
        G.put(root, f"UNC-UND{i}")
    G.put(root, "UNC-SQL0", assigned_agent="sql-coder")
    G.put(root, "UNC-M1", assigned_agent=["python-coder"])  # list, not a craft name
    G.put(root, "UNC-M2", test_required="yes")  # string, not a boolean
    G.put(root, "UNC-M3", test_required=0)  # integer, not a boolean
    G.put(root, "UNC-DONE-M", work_status="done", test_required="yes")  # done: out of the backlog
    return root


def _report(ac_root: Path) -> dict:
    return G.import_report_module().build_buildability_report(ac_root)


def _unclassifiable(report: dict) -> list[dict]:
    return [g for g in report["groups"] if g["reason_code"] == "unclassifiable"]


def test_unclassifiable_record_counted_as_unbuildable(tmp_path):
    # covers: BO-3500d-2-i
    # angle: criterion
    """The 3 malformed records form one unclassifiable group and are in the unbuildable count."""
    report = _report(_store(tmp_path))

    groups = _unclassifiable(report)
    assert len(groups) == 1
    assert groups[0]["count"] == 3
    assert isinstance(groups[0]["subject"], str) and groups[0]["subject"]
    assert report["unbuildable"]["count"] == 4  # 3 unclassifiable + 1 sql-coder
    # control: the real capability_gap record keeps its own group
    assert ("capability_gap", "sql-coder", 1) in G.group_tuples(report)


def test_unclassifiable_record_never_counted_as_buildable(tmp_path):
    # covers: BO-3500d-2-i
    # angle: failure
    """Fail-closed: the unmatched branch must not fall through to buildable (4, not 7)."""
    report = _report(_store(tmp_path))

    assert report["buildable"]["count"] == 4
    assert report["buildable"]["share"] == 0.5
    assert report["unbuildable"]["share"] == 0.5


def test_totals_still_add_up_with_unclassifiable_records_present(tmp_path):
    # covers: BO-3500d-2-i
    # angle: criterion
    """buildable + unbuildable == backlog_counted == 8, and the groups sum to unbuildable."""
    report = _report(_store(tmp_path))

    assert report["backlog_counted"] == 8
    assert report["buildable"]["count"] + report["unbuildable"]["count"] == report["backlog_counted"]
    assert sum(g["count"] for g in report["groups"]) == report["unbuildable"]["count"]


def test_unclassifiable_records_listed_individually_by_id(tmp_path):
    # covers: BO-3500d-2-i
    # angle: criterion
    """The group carries the ids of exactly its members: not the done one, not a buildable one."""
    report = _report(_store(tmp_path))

    (group,) = _unclassifiable(report)
    assert sorted(group["ac_ids"]) == sorted(MALFORMED_IDS)
    assert len(group["ac_ids"]) == group["count"]


def test_undeclared_producer_is_buildable_not_unclassifiable(tmp_path):
    # covers: BO-3500d-2-i
    # angle: boundary
    """Absent assigned_agent is buildable by the standing default; with one malformed
    record alongside, the group holds that record alone."""
    root = G.new_root(tmp_path)
    for i in range(3):
        G.put(root, f"UND-{i}")
    only_undeclared = _report(root)
    assert only_undeclared["buildable"]["count"] == 3
    assert only_undeclared["unbuildable"]["count"] == 0
    assert _unclassifiable(only_undeclared) == []
    assert only_undeclared["groups"] == []

    G.put(root, "UND-BAD", test_required="yes")
    mixed = _report(root)
    (group,) = _unclassifiable(mixed)
    assert group["ac_ids"] == ["UND-BAD"]
    assert mixed["buildable"]["count"] == 3
    assert mixed["unbuildable"]["count"] == 1


def test_unclassifiable_group_lists_ids_through_the_cli_subprocess(tmp_path):
    # covers: BO-3500d-2-i
    # angle: reachability
    """Real subprocess of fast_lane.py buildability-report over a store with malformed
    records: the unclassifiable group and its ac_ids are in the printed JSON."""
    root = _store(tmp_path)
    env, marker = S.install_report_spy(tmp_path)

    proc = subprocess.run(
        [sys.executable, str(S.FAST_LANE_PY), S.REPORT_SUBCOMMAND, "--ac-root", str(root)],
        capture_output=True, text=True, timeout=120, env=env,
    )

    assert proc.returncode == 0, proc.stderr
    assert S.spy_calls(marker) == 1
    report = json.loads(proc.stdout)
    (group,) = _unclassifiable(report)
    assert sorted(group["ac_ids"]) == sorted(MALFORMED_IDS)
    assert report["buildable"]["count"] == 4
    assert report["buildable"]["count"] + report["unbuildable"]["count"] == report["backlog_counted"] == 8
