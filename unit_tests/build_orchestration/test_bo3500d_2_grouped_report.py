"""RED tests for BO-3500d-2 -- the unbuildable share grouped by reason.

Target contract (the ``groups`` list that BO-3500d-1 left empty):

* ``build_buildability_report(...)["groups"]`` is a list of
  ``{reason_code, subject, count, ac_ids?}``; ``subject`` is the craft id (or the
  kind value), never only the reason category; every unbuildable requirement is
  in exactly one group; groups are ordered by ``count`` descending with a
  deterministic tie-break independent of the order records are found on disk.
* ``reason_code`` is READ FROM the producibility verdict, not re-declared.
* ``fast_lane.py buildability-report`` prints the same groups as JSON.

Fixtures come from ``yaml.safe_dump`` (see ``_bo3500d2_support``).
"""
from __future__ import annotations

import collections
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

REASON_CODES = {"unresolvable_craft", "capability_gap", "no_proof_defined", "proof_unavailable_here", "unclassifiable"}


def _main(tmp_path: Path, name: str = "store", **kw) -> Path:
    root = G.new_root(tmp_path, name)
    G.write_main_store(root, **kw)
    return root


def _report(ac_root: Path, **kw) -> dict:
    return G.import_report_module().build_buildability_report(ac_root, **kw)


def _run_cli(*argv: str, env=None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(S.FAST_LANE_PY), *argv],
        capture_output=True, text=True, timeout=120, env=env,
    )


def test_groups_named_by_specific_craft_or_kind(tmp_path):
    # covers: BO-3500d-2
    # angle: criterion
    """Each group's subject is the craft id, never only the reason category."""
    report = _report(_main(tmp_path))

    assert len(report["groups"]) == 4
    assert G.group_tuples(report) == G.MAIN_GROUPS
    for group in report["groups"]:
        assert isinstance(group["subject"], str) and group["subject"]
        assert group["subject"] not in REASON_CODES
        assert group["reason_code"] in REASON_CODES
    # control: the 5 done sql-coder records are not in the sql-coder group (4, not 9)
    sql = [g for g in report["groups"] if g["subject"] == "sql-coder"]
    assert len(sql) == 1 and sql[0]["count"] == 4


def test_group_sizes_sum_to_the_unbuildable_total(tmp_path):
    # covers: BO-3500d-2
    # angle: criterion
    """Sum of group counts == unbuildable count == 9; buildable + unbuildable == backlog."""
    report = _report(_main(tmp_path))

    assert report["unbuildable"]["count"] == G.MAIN_UNBUILDABLE
    assert sum(g["count"] for g in report["groups"]) == G.MAIN_UNBUILDABLE
    assert report["buildable"]["count"] == G.MAIN_BUILDABLE
    assert report["backlog_counted"] == G.MAIN_BACKLOG
    for group in report["groups"]:
        if "ac_ids" in group:
            assert len(group["ac_ids"]) == group["count"]
            assert len(set(group["ac_ids"])) == len(group["ac_ids"])


def test_record_with_two_reasons_lands_in_exactly_one_group(tmp_path):
    # covers: BO-3500d-2
    # angle: boundary
    """R declares an off-roster craft AND test_required: false. It is counted once,
    in the same group on every run, and no group total exceeds the unbuildable total."""
    root = G.new_root(tmp_path)
    G.put(root, "TWO-R", assigned_agent="sql-coder", test_required=False)
    G.put(root, "TWO-S", assigned_agent="sql-coder")
    G.put(root, "TWO-OK", assigned_agent="python-coder")  # control: buildable

    first = _report(root)
    assert first["unbuildable"]["count"] == 2
    assert first["buildable"]["count"] == 1
    assert sum(g["count"] for g in first["groups"]) == 2  # a double count would give 3
    assert 1 <= len(first["groups"]) <= 2
    all_ids = [i for g in first["groups"] for i in g.get("ac_ids", [])]
    assert len(all_ids) == len(set(all_ids))

    for _ in range(3):
        assert G.ordered_keys(_report(root)) == G.ordered_keys(first)

    # same grouping when the records sit in a different place on disk
    other = G.new_root(tmp_path, "other")
    G.put(other, "TWO-OK", subdir="z", assigned_agent="python-coder")
    G.put(other, "TWO-S", subdir="m", assigned_agent="sql-coder")
    G.put(other, "TWO-R", subdir="a", assigned_agent="sql-coder", test_required=False)
    assert G.ordered_keys(_report(other)) == G.ordered_keys(first)


def test_groups_ordered_largest_first_with_deterministic_ties(tmp_path):
    # covers: BO-3500d-2
    # angle: criterion
    """Descending by count; the frontend-coder / llm-expert tie orders the same on
    repeated runs AND when the two groups' records swap places on disk."""
    root_a = _main(tmp_path, "a")
    root_b = _main(tmp_path, "b", swap_tie_dirs=True)

    report_a = _report(root_a)
    counts = [g["count"] for g in report_a["groups"]]
    assert counts == [4, 2, 2, 1]
    assert report_a["groups"][0]["subject"] == "sql-coder"

    keys_a = G.ordered_keys(report_a)
    for _ in range(3):
        assert G.ordered_keys(_report(root_a)) == keys_a
    assert G.ordered_keys(_report(root_b)) == keys_a


def test_adding_the_largest_missing_craft_removes_its_group_and_raises_buildable(tmp_path):
    # covers: BO-3500d-2
    # angle: seam
    """Same store, two rosters. The largest group's craft is added to the roster:
    that group disappears, buildable rises by exactly its size, nothing else moves."""
    root = _main(tmp_path)
    before = _report(root)
    largest = before["groups"][0]
    assert (largest["subject"], largest["count"]) == ("sql-coder", 4)

    after = _report(root, roster=G.roster_with(largest["subject"]))

    assert all(g["subject"] != largest["subject"] for g in after["groups"])
    assert after["buildable"]["count"] == before["buildable"]["count"] + largest["count"]
    assert after["unbuildable"]["count"] == before["unbuildable"]["count"] - largest["count"]
    assert after["backlog_counted"] == before["backlog_counted"]
    remaining = {t for t in G.group_tuples(before) if t[1] != largest["subject"]}
    assert G.group_tuples(after) == remaining
    assert sum(g["count"] for g in after["groups"]) == after["unbuildable"]["count"]


def test_report_reason_codes_are_the_same_set_the_refusals_emit(tmp_path, monkeypatch):
    # covers: BO-3500d-2
    # angle: seam
    """The REAL verdict's per-record codes are the oracle: the report's per-code totals
    match them, and a code the verdict newly emits reaches the report with no edit."""
    root = _main(tmp_path)
    mod = G.import_report_module()
    if str(S.BO_DIR) not in sys.path:
        sys.path.insert(0, str(S.BO_DIR))
    from _fl_producibility import compute_producibility_verdict  # noqa: PLC0415

    not_done = [p.stem for p in sorted(root.rglob("*.yaml")) if "DONE" not in p.stem]
    oracle = compute_producibility_verdict(not_done, ac_root=root)
    emitted = collections.Counter(e["reason_code"] for e in oracle["unproducible"])
    assert sum(emitted.values()) == G.MAIN_UNBUILDABLE

    report = mod.build_buildability_report(root)
    per_code = collections.Counter()
    for g in report["groups"]:
        per_code[g["reason_code"]] += g["count"]
    assert set(per_code) <= set(emitted)
    assert per_code == emitted

    real = mod.compute_producibility_verdict

    def relabelled(*args, **kwargs):
        verdict = real(*args, **kwargs)
        for entry in verdict["unproducible"]:
            if entry["reason_code"] == "capability_gap":
                entry["reason_code"] = "zz_code_added_to_verdict"
        return verdict

    monkeypatch.setattr(mod, "compute_producibility_verdict", relabelled)
    novel = mod.build_buildability_report(root)
    novel_total = sum(g["count"] for g in novel["groups"] if g["reason_code"] == "zz_code_added_to_verdict")
    assert novel_total == 8  # 4 sql + 2 frontend + 2 llm, carried through unedited
    assert sum(g["count"] for g in novel["groups"]) == G.MAIN_UNBUILDABLE


def test_grouped_report_is_produced_by_the_cli_subprocess(tmp_path):
    # covers: BO-3500d-2
    # angle: reachability
    """Real subprocess of fast_lane.py buildability-report: the groups and their counts
    are in the printed JSON, and the report function really ran."""
    root = _main(tmp_path)
    env, marker = S.install_report_spy(tmp_path)

    proc = _run_cli(S.REPORT_SUBCOMMAND, "--ac-root", str(root), env=env)

    assert proc.returncode == 0, proc.stderr
    assert S.spy_calls(marker) == 1
    report = json.loads(proc.stdout)
    assert {(g["reason_code"], g["subject"], g["count"]) for g in report["groups"]} == G.MAIN_GROUPS
    assert [g["count"] for g in report["groups"]] == [4, 2, 2, 1]
    assert sum(g["count"] for g in report["groups"]) == report["unbuildable"]["count"] == G.MAIN_UNBUILDABLE
