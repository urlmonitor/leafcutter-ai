"""RED tests for BO-3500d-1 -- the on-demand buildability report.

Target contract (does not exist yet):

* ``scripts/build_orchestration/_fl_backlog_report.py`` exposes
  - ``is_not_yet_done(record: dict) -> bool`` -- THE single predicate for
    "not yet done" (looked up as a module global at call time);
  - ``build_buildability_report(ac_root: Path, *, roster=None, registry_path=None) -> dict``
    returning ``{produced_at: ISO-8601 str, backlog_counted: int,
    buildable: {count, share}, unbuildable: {count, share},
    duration_seconds: float, groups: list}``. ``share`` is a FRACTION in
    [0, 1] taken over ``backlog_counted``.
* ``fast_lane.py buildability-report [--ac-root DIR]`` prints that structure as
  JSON and exits 0. It accepts NO component / craft / AC-id argument.

Fixtures come from ``yaml.safe_dump`` (see ``_bo3500d_support``).
"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

_SUPPORT_PATH = Path(__file__).resolve().parent / "_bo3500d_support.py"
_spec = importlib.util.spec_from_file_location("_bo3500d_support", _SUPPORT_PATH)
assert _spec is not None and _spec.loader is not None
S = importlib.util.module_from_spec(_spec)
sys.modules["_bo3500d_support"] = S
_spec.loader.exec_module(S)


def _store(tmp_path: Path) -> Path:
    ac_root = tmp_path / "docs" / "acceptance-criteria"
    ac_root.mkdir(parents=True)
    S.write_known_split(ac_root)
    return ac_root


def _report(ac_root: Path) -> dict:
    mod = S.import_report_module()
    return mod.build_buildability_report(ac_root)


def _run_cli(*argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(S.FAST_LANE_PY), *argv],
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_report_states_buildable_and_unbuildable_counts(tmp_path):
    # covers: BO-3500d-1
    # angle: criterion
    """Hand-computed split: 6 buildable + 4 unbuildable; the 3 done records are excluded."""
    report = _report(_store(tmp_path))

    assert report["buildable"]["count"] == S.BUILDABLE
    assert report["unbuildable"]["count"] == S.UNBUILDABLE
    # control: the done records (one sql-coder, one test_required:false) must not leak in
    assert report["buildable"]["count"] + report["unbuildable"]["count"] == S.BACKLOG


def test_report_states_each_figure_as_count_and_share(tmp_path):
    # covers: BO-3500d-1
    # angle: criterion
    """Both figures carry count and share; shares are over backlog_counted (0.6 / 0.4)."""
    report = _report(_store(tmp_path))

    assert report["backlog_counted"] == S.BACKLOG
    for key in ("buildable", "unbuildable"):
        assert set(report[key]) >= {"count", "share"}
        assert isinstance(report[key]["count"], int)
    assert report["buildable"]["share"] == pytest.approx(S.BUILDABLE / S.BACKLOG)
    assert report["unbuildable"]["share"] == pytest.approx(S.UNBUILDABLE / S.BACKLOG)
    # a denominator of all records (13) would give 6/13, not 0.6 -- distinct on purpose
    assert report["buildable"]["share"] != pytest.approx(S.BUILDABLE / len(S.KNOWN_SPLIT))


def test_report_carries_produced_at_and_backlog_size(tmp_path):
    # covers: BO-3500d-1
    # angle: criterion
    """produced_at (ISO-8601 string) and backlog_counted are fields of the structure."""
    report = _report(_store(tmp_path))

    assert isinstance(report["produced_at"], str)
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", report["produced_at"])
    assert report["backlog_counted"] == S.BACKLOG
    assert isinstance(report["backlog_counted"], int)
    assert isinstance(report["groups"], list)


def test_report_takes_no_argument_but_the_request(tmp_path):
    # covers: BO-3500d-1
    # angle: reachability
    """Real subprocess of the production CLI: whole-backlog report, exit 0, JSON consumed;
    any component / craft / id argument is refused rather than read or defaulted."""
    ac_root = _store(tmp_path)

    proc = _run_cli(S.REPORT_SUBCOMMAND, "--ac-root", str(ac_root))
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["buildable"]["count"] == S.BUILDABLE
    assert report["unbuildable"]["count"] == S.UNBUILDABLE
    assert report["backlog_counted"] == S.BACKLOG

    for flag in ("--component", "--craft", "--ac-id", "--ac"):
        refused = _run_cli(S.REPORT_SUBCOMMAND, "--ac-root", str(ac_root), flag, "x")
        assert refused.returncode != 0, f"{flag} must not be accepted by the report"
        assert refused.stdout.strip() == "" or "backlog_counted" not in refused.stdout


def test_report_reflects_a_changed_backlog_on_re_run(tmp_path):
    # covers: BO-3500d-1
    # angle: criterion
    """Mutate the store between two reports in ONE process: the second shows the new state."""
    ac_root = _store(tmp_path)
    first = _report(ac_root)
    assert first["backlog_counted"] == S.BACKLOG

    S.write_ac(ac_root, "FLR-D1", work_status="todo", assigned_agent="sql-coder")  # done -> unbuildable
    S.write_ac(ac_root, "FLR-N1", work_status="todo", assigned_agent="python-coder")  # new buildable
    second = _report(ac_root)

    assert second["backlog_counted"] == S.BACKLOG + 2
    assert second["buildable"]["count"] == S.BUILDABLE + 1
    assert second["unbuildable"]["count"] == S.UNBUILDABLE + 1


def test_not_yet_done_predicate_shared_across_the_report(tmp_path, monkeypatch):
    # covers: BO-3500d-1
    # angle: seam
    """Replace the single predicate: the total and BOTH figures move with it, and the
    verdict stays the one producibility function (counts match it as oracle)."""
    ac_root = _store(tmp_path)
    mod = S.import_report_module()

    baseline = mod.build_buildability_report(ac_root)
    assert baseline["backlog_counted"] == S.BACKLOG

    # oracle: the real producibility verdict over the same not-done ids
    if str(S.BO_DIR) not in sys.path:
        sys.path.insert(0, str(S.BO_DIR))
    from _fl_producibility import compute_producibility_verdict  # noqa: PLC0415

    not_done = [f"FLR-{s}" for s, ws, _a, _t in S.KNOWN_SPLIT if ws != "done"]
    oracle = compute_producibility_verdict(not_done, ac_root=ac_root)
    assert baseline["unbuildable"]["count"] == len(oracle["unproducible"])

    monkeypatch.setattr(mod, "is_not_yet_done", lambda record: str(record.get("id", "")).startswith("FLR-U"))
    narrowed = mod.build_buildability_report(ac_root)

    assert narrowed["backlog_counted"] == S.UNBUILDABLE
    assert narrowed["unbuildable"]["count"] == S.UNBUILDABLE
    assert narrowed["buildable"]["count"] == 0
    assert narrowed["unbuildable"]["share"] == pytest.approx(1.0)
