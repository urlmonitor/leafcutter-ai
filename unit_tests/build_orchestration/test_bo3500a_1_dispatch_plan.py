"""
MODULE: unit_tests/build_orchestration/test_bo3500a_1_dispatch_plan.py
GOAL: RED tests for BO-3500a-1 — each member of a build set is produced by the
      craft that member declares. Contract: see _bo3500a_1_support.py.
"""
from __future__ import annotations

import json

import pytest
from unit_tests.build_orchestration._bo3500a_1_support import (
    REPO_ROOT,
    RecordingDispatcher,
    import_plan_module,
    make_roster,
    run_cli,
    write_member,
    write_roster_file,
)

THREE = ["python-coder", "documentation-expert", "architecture-diagram-author"]


@pytest.fixture
def store(tmp_path):
    ac_root = tmp_path / "acs"
    work = tmp_path / "work"
    work.mkdir()
    write_member(ac_root, "T-1", craft="python-coder", artifact="out/code.py")
    write_member(ac_root, "T-2", craft="documentation-expert", artifact="out/page.md",
                 depends_on=["T-1"])
    write_member(ac_root, "T-3", craft="architecture-diagram-author",
                 artifact="out/diagram.md", depends_on=["T-2"])
    return ac_root, work


def test_each_member_dispatched_to_its_declared_craft(store):
    # covers: BO-3500a-1
    # angle: criterion
    """Every member reaches exactly the craft it declares; none reaches another."""
    ac_root, work = store
    mod = import_plan_module()
    disp = RecordingDispatcher(ac_root)
    mod.execute_dispatch_plan(
        ["T-1", "T-2", "T-3"], ac_root=ac_root, roster=make_roster(THREE),
        dispatcher=disp, work_tree=work,
    )
    assert disp.calls == [
        ("T-1", "python-coder"),
        ("T-2", "documentation-expert"),
        ("T-3", "architecture-diagram-author"),
    ]


def test_dispatch_and_artifact_asserted_as_a_pair(store):
    # covers: BO-3500a-1
    # angle: real_artifact
    """Dispatch recorded AND artifact on disk; either alone fails."""
    ac_root, work = store
    mod = import_plan_module()
    roster = make_roster(THREE)

    disp = RecordingDispatcher(ac_root)
    res = mod.execute_dispatch_plan(["T-1", "T-2", "T-3"], ac_root=ac_root, roster=roster,
                                    dispatcher=disp, work_tree=work)
    assert len(disp.calls) == 3
    assert [e["artifact_present"] for e in res["account"]] == [True, True, True]
    assert res["ok"] is True
    for rel in ("out/code.py", "out/page.md", "out/diagram.md"):
        assert (work / rel).is_file()

    # Dispatch recorded but nothing written: must fail.
    work2 = work.parent / "work2"
    work2.mkdir()
    lazy = RecordingDispatcher(ac_root, write=False)
    res2 = mod.execute_dispatch_plan(["T-1", "T-2", "T-3"], ac_root=ac_root, roster=roster,
                                     dispatcher=lazy, work_tree=work2)
    assert len(lazy.calls) == 3
    assert [e["artifact_present"] for e in res2["account"]] == [False, False, False]
    assert res2["ok"] is False

    # File already on disk that no dispatch produced: must not count.
    work3 = work.parent / "work3"
    (work3 / "out").mkdir(parents=True)
    (work3 / "out" / "code.py").write_text("pre-existing\n", encoding="utf-8")
    res3 = mod.execute_dispatch_plan(["T-1"], ac_root=ac_root, roster=roster,
                                     dispatcher=RecordingDispatcher(ac_root, write=False),
                                     work_tree=work3)
    assert res3["account"][0]["artifact_present"] is False
    assert res3["ok"] is False


def test_run_account_names_one_handoff_per_member(store):
    # covers: BO-3500a-1
    # angle: criterion
    """Exactly one account entry per member, with declared craft and source."""
    ac_root, work = store
    mod = import_plan_module()
    res = mod.execute_dispatch_plan(
        ["T-1", "T-2", "T-3"], ac_root=ac_root, roster=make_roster(THREE),
        dispatcher=RecordingDispatcher(ac_root), work_tree=work,
    )
    account = res["account"]
    assert len(account) == 3
    assert [(e["ac_id"], e["craft"], e["source"]) for e in account] == [
        ("T-1", "python-coder", "declared"),
        ("T-2", "documentation-expert", "declared"),
        ("T-3", "architecture-diagram-author", "declared"),
    ]
    assert account[1]["artifacts"] == ["out/page.md"]


def test_all_code_set_run_is_unchanged_from_baseline(tmp_path):
    # covers: BO-3500a-1
    # angle: boundary
    """All-code set: python-coder in dependency order and nothing else."""
    ac_root = tmp_path / "acs"
    work = tmp_path / "work"
    work.mkdir()
    write_member(ac_root, "C-1", craft="python-coder")
    write_member(ac_root, "C-2", craft="python-coder", depends_on=["C-1"])
    mod = import_plan_module()
    disp = RecordingDispatcher(ac_root)
    res = mod.execute_dispatch_plan(
        ["C-1", "C-2"], ac_root=ac_root, roster=make_roster(["python-coder", "test-writer"]),
        dispatcher=disp, work_tree=work,
    )
    # Baseline (today's lane): one python-coder dispatch per member, in order.
    assert disp.calls == [("C-1", "python-coder"), ("C-2", "python-coder")]
    assert set(res) == {"refused", "ok", "account"}
    assert res["refused"] is False
    assert [set(e) for e in res["account"]] == [
        {"ac_id", "craft", "source", "artifacts", "artifact_present"}
    ] * 2
    assert [e["artifacts"] for e in res["account"]] == [[], []]


def test_roster_is_data_not_a_literal_frozenset(tmp_path):
    # covers: BO-3500a-1
    # angle: seam
    """A craft absent from the old frozenset is dispatched when the roster names it,
    and the shipped roster file is exactly today's pair."""
    ac_root = tmp_path / "acs"
    work = tmp_path / "work"
    work.mkdir()
    write_member(ac_root, "R-1", craft="llm-expert")
    mod = import_plan_module()
    disp = RecordingDispatcher(ac_root)
    res = mod.execute_dispatch_plan(
        ["R-1"], ac_root=ac_root, roster=make_roster(["python-coder", "llm-expert"]),
        dispatcher=disp, work_tree=work,
    )
    assert res["refused"] is False
    assert disp.calls == [("R-1", "llm-expert")]

    shipped = mod.load_roster(REPO_ROOT / "config" / "fast_lane_roster.json")
    assert {p["id"] for p in shipped["producers"]} == {"python-coder", "test-writer"}
    assert len(shipped["producers"]) == 2
    assert shipped["default_producer"] == "python-coder"


def test_fast_lane_cli_prints_dispatch_plan_json(store, tmp_path):
    # covers: BO-3500a-1
    # angle: reachability
    """Real subprocess: exit 0 and JSON with roster, default_producer, members."""
    ac_root, _ = store
    roster_path = write_roster_file(tmp_path, make_roster(THREE))
    proc = run_cli(["T-1", "T-2", "T-3"], ac_root, roster_path)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["roster"] == THREE
    assert out["default_producer"] == "python-coder"
    assert out["members"] == [
        {"ac_id": "T-1", "craft": "python-coder", "source": "declared"},
        {"ac_id": "T-2", "craft": "documentation-expert", "source": "declared"},
        {"ac_id": "T-3", "craft": "architecture-diagram-author", "source": "declared"},
    ]
