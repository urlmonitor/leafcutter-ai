"""RED tests for BO-3500d-3 -- the buildability report gives starting points as
well as records, both from the one reading of the backlog.

Report extension under test::

    {startable: {count, share}, buildable_records: {count, share},
     operator_facing_figure: "startable",
     blockers: [{ac_id, starting_points_blocked}]}

Conventions fixed by these tests (the AC leaves them open):

* A *starting point* is any not-yet-done record an operator could point at.
  It is *startable* when its connected build set (the resolver's notion:
  subtree via ``covered_by`` plus unmet ``depends_on`` closure) contains no
  unbuildable record.
* ``share`` is a fraction of ``backlog_counted`` (as for the existing figures).
* ``starting_points_blocked`` for an unbuildable record is the number of
  BUILDABLE records that are not startable because that record is in their
  connected build set (the gap between the two figures, attributed).

Read count is measured by counting YAML parses, never a duration. Every AC
YAML is written with ``yaml.safe_dump``.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import yaml

_SUPPORT_PATH = Path(__file__).resolve().parent / "_bo3500d_support.py"
_spec = importlib.util.spec_from_file_location("_bo3500d_support", _SUPPORT_PATH)
assert _spec is not None and _spec.loader is not None
S = importlib.util.module_from_spec(_spec)
sys.modules["_bo3500d_support"] = S
_spec.loader.exec_module(S)


def _write(ac_root: Path, ac_id: str, *, depends_on=(), covered_by=(), level="L2", **kw) -> None:
    data = S.ac_dict(ac_id, **kw)
    data["level"] = level
    data["depends_on"] = list(depends_on)
    data["covered_by"] = list(covered_by)
    sub = ac_root / "synthetic-component"
    sub.mkdir(parents=True, exist_ok=True)
    (sub / f"{ac_id}.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def _unbuildable(ac_root: Path, ac_id: str, **kw) -> None:
    _write(ac_root, ac_id, assigned_agent="python-coder", test_required=False, **kw)


def _buildable(ac_root: Path, ac_id: str, **kw) -> None:
    _write(ac_root, ac_id, assigned_agent="python-coder", **kw)


def _reach_store(root: Path) -> Path:
    """10-record backlog. U blocks A1..A5; V blocks B1; C1, C2 are free.

    buildable records = 8 (A1-5, B1, C1, C2); startable = 2 (C1, C2).
    """
    ac_root = root / "reach"
    ac_root.mkdir()
    _unbuildable(ac_root, "RP-U")
    _unbuildable(ac_root, "RP-V")
    for i in range(1, 6):
        _buildable(ac_root, f"RP-A{i}", depends_on=["RP-U"])
    _buildable(ac_root, "RP-B1", depends_on=["RP-V"])
    _buildable(ac_root, "RP-C1")
    _buildable(ac_root, "RP-C2")
    return ac_root


class _ParseCounter:
    def __init__(self) -> None:
        self.total = 0
        self.per_file: Counter = Counter()

    def note(self, stream) -> None:
        self.total += 1
        name = getattr(stream, "name", None)
        if isinstance(name, str):
            self.per_file[name] += 1


def _count_parses(monkeypatch, fn):
    counter = _ParseCounter()
    real_load, real_load_all = yaml.load, yaml.load_all

    def load(stream, *a, **k):
        counter.note(stream)
        return real_load(stream, *a, **k)

    def load_all(stream, *a, **k):
        counter.note(stream)
        return real_load_all(stream, *a, **k)

    monkeypatch.setattr(yaml, "load", load)
    monkeypatch.setattr(yaml, "load_all", load_all)
    result = fn()
    return counter, result


def _chained_store(root: Path, n: int) -> Path:
    """*n* buildable records in dependency chains of 10, plus one unbuildable tail record."""
    ac_root = root / f"chain_{n}"
    ac_root.mkdir()
    for i in range(n):
        deps = [f"CH-{i - 1:05d}"] if i % 10 else []
        _buildable(ac_root, f"CH-{i:05d}", depends_on=deps)
    _unbuildable(ac_root, "CH-ZZZZZ")
    return ac_root


def _report(ac_root: Path) -> dict:
    return S.import_report_module().build_buildability_report(ac_root)


def test_startable_figure_lower_when_an_unbuildable_is_reachable(tmp_path):
    # covers: BO-3500d-3
    # angle: criterion
    """startable.count < buildable_records.count when an unbuildable is reachable from buildable ones."""
    report = _report(_reach_store(tmp_path))

    assert "startable" in report and "buildable_records" in report
    assert report["backlog_counted"] == 10
    assert report["buildable_records"]["count"] == 8
    assert report["startable"]["count"] == 2
    assert report["startable"]["count"] < report["buildable_records"]["count"]
    assert report["startable"]["share"] == 0.2
    assert report["buildable_records"]["share"] == 0.8


def test_both_figures_present_and_labelled(tmp_path):
    # covers: BO-3500d-3
    # angle: criterion
    """Both figures sit under distinct labels, each with count and share; the earlier figures stay."""
    report = _report(_reach_store(tmp_path))

    for key in ("startable", "buildable_records"):
        assert key in report, f"missing {key}"
        assert set(report[key]) >= {"count", "share"}
    assert report["startable"] is not report["buildable_records"]
    assert report["startable"] != report["buildable_records"]
    # the pre-existing figures are still produced
    assert report["buildable"]["count"] == 8
    assert report["unbuildable"]["count"] == 2


def test_report_names_which_figure_describes_operator_experience(tmp_path):
    # covers: BO-3500d-3
    # angle: criterion
    """operator_facing_figure is the literal 'startable', and it names a key that exists in the report."""
    report = _report(_reach_store(tmp_path))

    assert report.get("operator_facing_figure") == "startable"
    assert report[report["operator_facing_figure"]]["count"] == 2


def test_startable_figure_derived_from_a_single_read(tmp_path, monkeypatch):
    # covers: BO-3500d-3
    # angle: seam
    """2,000-record backlog with edges, every starting point covered: each file parsed exactly once."""
    n = 2000
    ac_root = _chained_store(tmp_path, n)
    mod = S.import_report_module()

    counter, report = _count_parses(monkeypatch, lambda: mod.build_buildability_report(ac_root))

    assert report["backlog_counted"] == n + 1
    assert "startable" in report
    assert report["startable"]["count"] == n  # chains of buildable records, none reach the tail unbuildable
    assert counter.total == n + 1, f"expected {n + 1} parses (one read), got {counter.total}"
    assert len(counter.per_file) == n + 1
    assert max(counter.per_file.values()) == 1


def test_read_count_independent_of_starting_point_count(tmp_path, monkeypatch):
    # covers: BO-3500d-3
    # angle: boundary
    """10 vs 1,000 starting points: reads per record identical (1); read count tracks files, not starting points."""
    mod = S.import_report_module()
    totals = {}
    for n in (10, 1000):
        ac_root = _chained_store(tmp_path, n)
        counter, report = _count_parses(monkeypatch, lambda root=ac_root: mod.build_buildability_report(root))
        monkeypatch.undo()
        assert report["startable"]["count"] == n
        totals[n] = counter.total

    assert totals[10] == 11
    assert totals[1000] == 1001
    assert totals[1000] / 1001 == totals[10] / 11


def test_blocker_reach_attribution_identifies_the_worst_record(tmp_path):
    # covers: BO-3500d-3
    # angle: criterion
    """blockers ranks the record blocking the most starting points first, with the correct count."""
    report = _report(_reach_store(tmp_path))

    blockers = report.get("blockers")
    assert isinstance(blockers, list) and len(blockers) == 2
    assert blockers[0] == {"ac_id": "RP-U", "starting_points_blocked": 5}
    assert blockers[1] == {"ac_id": "RP-V", "starting_points_blocked": 1}
    gap = report["buildable_records"]["count"] - report["startable"]["count"]
    assert sum(b["starting_points_blocked"] for b in blockers) == gap


def test_graph_edges_match_the_resolvers_notion_of_connectedness(tmp_path):
    # covers: BO-3500d-3
    # angle: seam
    """Startable count equals the count obtained by asking resolve_connected_build_set for every
    not-done id: depends_on edges, subtree containment, and an already-done prerequisite all count
    the way the resolver counts them."""
    ac_root = tmp_path / "mixed"
    ac_root.mkdir()
    _unbuildable(ac_root, "MX-U")
    _write(ac_root, "MX-DONE", work_status="done", assigned_agent="python-coder", test_required=False)
    # subtree containment: parent P covers C1 (free) and C2 (depends on unbuildable U)
    _write(ac_root, "MX-P", level="L1", covered_by=["MX-C1", "MX-C2"], assigned_agent="python-coder")
    _buildable(ac_root, "MX-C1")
    _buildable(ac_root, "MX-C2", depends_on=["MX-U"])
    # transitive depends_on: T3 -> T2 -> U
    _buildable(ac_root, "MX-T2", depends_on=["MX-U"])
    _buildable(ac_root, "MX-T3", depends_on=["MX-T2"])
    # met (done) prerequisite does not block
    _buildable(ac_root, "MX-F1", depends_on=["MX-DONE"])
    _buildable(ac_root, "MX-F2")

    report = _report(ac_root)

    if str(S.BO_DIR) not in sys.path:
        sys.path.insert(0, str(S.BO_DIR))
    import fast_lane  # noqa: PLC0415

    unbuildable_ids = {i for g in report["groups"] for i in g["ac_ids"]}
    assert unbuildable_ids == {"MX-U"}
    backlog_ids = [
        "MX-U", "MX-P", "MX-C1", "MX-C2", "MX-T2", "MX-T3", "MX-F1", "MX-F2",
    ]
    expected = 0
    for ac_id in backlog_ids:
        members = fast_lane.resolve_connected_build_set(ac_id, ac_root=ac_root)
        if members and not (set(members) & unbuildable_ids):
            expected += 1

    assert expected == 3  # sanity-pin the oracle: only C1, F1, F2 are startable
    assert report["backlog_counted"] == len(backlog_ids)
    assert report["startable"]["count"] == expected


def test_report_subcommand_states_both_figures_as_a_subprocess(tmp_path):
    # covers: BO-3500d-3
    # angle: reachability
    """Production CLI as a real subprocess over a fixture store: printed JSON carries both figures."""
    ac_root = _reach_store(tmp_path)

    proc = subprocess.run(
        [sys.executable, str(S.FAST_LANE_PY), S.REPORT_SUBCOMMAND, "--ac-root", str(ac_root)],
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["startable"]["count"] == 2
    assert report["buildable_records"]["count"] == 8
    assert report["operator_facing_figure"] == "startable"
    assert report["blockers"][0]["ac_id"] == "RP-U"
