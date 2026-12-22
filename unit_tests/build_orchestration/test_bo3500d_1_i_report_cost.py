"""RED tests for BO-3500d-1-i -- the report reads the backlog once, times itself,
and is never produced as a side effect of a build run.

Read count is measured by counting YAML parses (``yaml.load`` / ``load_all``,
which ``yaml.safe_load`` goes through) -- never a duration.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import pytest
import yaml

_SUPPORT_PATH = Path(__file__).resolve().parent / "_bo3500d_support.py"
_spec = importlib.util.spec_from_file_location("_bo3500d_support", _SUPPORT_PATH)
assert _spec is not None and _spec.loader is not None
S = importlib.util.module_from_spec(_spec)
sys.modules["_bo3500d_support"] = S
_spec.loader.exec_module(S)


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


def _bulk_store(tmp_path: Path, n: int) -> Path:
    ac_root = tmp_path / f"store_{n}"
    ac_root.mkdir()
    S.write_bulk(ac_root, n)
    return ac_root


def test_backlog_read_exactly_once_per_report(tmp_path, monkeypatch):
    # covers: BO-3500d-1-i
    # angle: seam
    """2,000 records: every record file is parsed exactly once for one report."""
    n = 2000
    ac_root = _bulk_store(tmp_path, n)
    mod = S.import_report_module()

    counter, report = _count_parses(monkeypatch, lambda: mod.build_buildability_report(ac_root))

    assert report["backlog_counted"] == n
    assert counter.total == n, f"expected {n} parses (one read), got {counter.total}"
    assert counter.per_file, "parses must be observable per file"
    assert max(counter.per_file.values()) == 1
    assert len(counter.per_file) == n


def test_read_count_does_not_grow_with_records_classified(tmp_path, monkeypatch):
    # covers: BO-3500d-1-i
    # angle: boundary
    """100 vs 1,000 records: reads-per-record is identical (1) -- one more record, no extra read."""
    mod = S.import_report_module()
    results = {}
    for n in (100, 1000):
        ac_root = _bulk_store(tmp_path, n)
        counter, report = _count_parses(monkeypatch, lambda root=ac_root: mod.build_buildability_report(root))
        assert report["backlog_counted"] == n
        results[n] = counter.total
        monkeypatch.undo()

    assert results[100] == 100
    assert results[1000] == 1000
    assert results[1000] / 1000 == results[100] / 100


def test_report_states_its_own_measured_duration(tmp_path, monkeypatch):
    # covers: BO-3500d-1-i
    # angle: criterion
    """duration_seconds is a real number from the report's own clock: two fake clocks with
    different tick sizes give different durations in the same 10:1 ratio (a constant fails)."""
    ac_root = _bulk_store(tmp_path, 5)
    mod = S.import_report_module()

    def run_with_tick(tick: float) -> float:
        state = {"t": 1000.0}

        def now() -> float:
            state["t"] += tick
            return state["t"]

        def now_ns() -> int:
            return int(now() * 1e9)

        with monkeypatch.context() as m:
            m.setattr(time, "monotonic", now)
            m.setattr(time, "perf_counter", now)
            m.setattr(time, "monotonic_ns", now_ns)
            m.setattr(time, "perf_counter_ns", now_ns)
            return mod.build_buildability_report(ac_root)["duration_seconds"]

    fast, slow = run_with_tick(0.5), run_with_tick(5.0)

    for value in (fast, slow):
        assert isinstance(value, (int, float)) and not isinstance(value, bool)
        assert value > 0
    assert slow == pytest.approx(fast * 10, rel=1e-6)


def test_report_subcommand_states_duration_when_run_as_a_subprocess(tmp_path):
    # covers: BO-3500d-1-i
    # angle: reachability
    """Production CLI as a real subprocess: exit 0, duration_seconds a non-negative number."""
    ac_root = _bulk_store(tmp_path, 20)

    proc = subprocess.run(
        [sys.executable, str(S.FAST_LANE_PY), S.REPORT_SUBCOMMAND, "--ac-root", str(ac_root)],
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["backlog_counted"] == 20
    duration = report["duration_seconds"]
    assert isinstance(duration, (int, float)) and not isinstance(duration, bool)
    assert duration >= 0


def test_build_run_does_not_produce_the_report(tmp_path):
    # covers: BO-3500d-1-i
    # angle: failure
    """Execute the real build-step subcommands in a spied subprocess env: the report entry
    point is never invoked. Positive control: the report subcommand IS seen by the same spy."""
    ac_root = tmp_path / "ac"
    ac_root.mkdir()
    S.write_known_split(ac_root)
    env, marker = S.install_report_spy(tmp_path)

    # positive control -- proves the spy observes a real invocation (RED until the subcommand exists)
    control = subprocess.run(
        [sys.executable, str(S.FAST_LANE_PY), S.REPORT_SUBCOMMAND, "--ac-root", str(ac_root)],
        capture_output=True, text=True, timeout=120, env=env,
    )
    assert control.returncode == 0, control.stderr
    assert S.spy_calls(marker) == 1
    marker.unlink()

    build_steps = [
        ["roster"],
        ["select_batch", "--ac-root", str(ac_root), "--limit", "3"],
        ["select_connected", "--ac", "FLR-B1", "--ac-root", str(ac_root)],
        ["check_producibility", "--ac-ids", "FLR-B1,FLR-U1", "--ac-root", str(ac_root)],
        ["dispatch_plan", "--ac-ids", "FLR-B1,FLR-U3", "--ac-root", str(ac_root)],
    ]
    for step in build_steps:
        proc = subprocess.run(
            [sys.executable, str(S.FAST_LANE_PY), *step],
            capture_output=True, text=True, timeout=120, env=env,
        )
        assert "invalid choice" not in proc.stderr, f"{step[0]} did not run: {proc.stderr}"
        assert proc.stdout.strip(), f"{step[0]} produced no output"

    assert S.spy_calls(marker) == 0
