"""DK-900c-1: each live model step gets one usage record with its four counts and its model."""

from __future__ import annotations

import contextlib
import importlib.util
import json
import subprocess
import sys

from kernel.persistence.run_store import FileRunStore
from tests.kernel import run_usage_support as sup
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)

IMPLEMENT = (7100, 7400, 18300, 12400)
WANTED = dict(zip(sup.FIELDS, (*IMPLEMENT, 45200), strict=True))


def _implemented(folder):
    """Run gr-build-0301 with a code step and the completed implement step nr-0301-4."""
    store = sup.new_run(FileRunStore(folder / "root"), sup.BUILD)
    sup.add_step(store, sup.BUILD, "nr-0301-3", "red_gate")
    sup.add_step(store, sup.BUILD, "nr-0301-4", "implement", sup.usage_of(*IMPLEMENT))
    return store


def _record_again(store, step_id, usage, **extra):
    sup.usage_module().record_usage(
        store, sup.BUILD, step_id, agent="python-coder", provider="claude", usage=usage, **extra)


def _files(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes()
            for p in folder.rglob("*") if p.is_file() and p.suffix != ".lock"}


def test_exactly_one_usage_record_per_live_step_even_when_recorded_twice(tmp_path):
    # covers: DK-900c-1
    # angle: criterion
    store = _implemented(tmp_path)
    before = _files(tmp_path)

    _record_again(store, "nr-0301-4", [sup.usage_of(1, 1, 1, 1)])
    _record_again(store, "nr-0301-3", [])

    assert [(r["run_id"], r["step_id"]) for r in sup.records(store, sup.BUILD)] == [
        (sup.BUILD, "nr-0301-4")]
    assert sup.records(store, sup.BUILD)[0]["total_tokens"] == 45200, "the first write wins"
    assert _files(tmp_path) == before, "recording again wrote a second record"


def test_usage_record_carries_four_counts_and_computed_total(tmp_path):
    # covers: DK-900c-1
    # angle: criterion
    store = sup.new_run(FileRunStore(tmp_path), sup.BUILD)
    sup.add_step(store, sup.BUILD, "nr-0301-3", "red_gate")
    with contextlib.suppress(TypeError, ValueError):  # a supplied total: refused or ignored
        _record_again(store, "nr-0301-3", [sup.usage_of(*IMPLEMENT)], total_tokens=1)
    sup.add_step(store, sup.BUILD, "nr-0301-4", "implement", sup.usage_of(*IMPLEMENT))

    found = {r["step_id"]: r for r in sup.records(store, sup.BUILD)}

    assert {name: found["nr-0301-4"][name] for name in sup.FIELDS} == WANTED
    assert all(r["total_tokens"] == 45200 for r in found.values())


def test_usage_record_carries_model_provider_kind_and_source(tmp_path):
    # covers: DK-900c-1
    # angle: criterion
    record = sup.records(_implemented(tmp_path), sup.BUILD)[0]

    assert (record["model_id"], record["provider"], record["usage_kind"], record["source"]) == (
        "claude-opus-5-5", "claude", "live", "provider-response")
    assert record["unknown_reason"] is None and record["reported_in_live_totals"] is True


def test_shared_fields_match_the_existing_telemetry_record_and_agent_is_named(tmp_path):
    # covers: DK-900c-1
    # angle: criterion
    spec = importlib.util.spec_from_file_location(
        "telemetry_for_dk900c", sup.ROOT / "scripts/agent-health/agent_telemetry.py")
    telemetry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(telemetry)
    sink = tmp_path / "telemetry.jsonl"
    telemetry.emit_agent_telemetry(
        {"lane": "fast", "agent": "python-coder", "duration_ms": 1, "input_tokens": 7100,
         "output_tokens": 7400, "cache_read_tokens": 12400}, sink_path=sink)
    existing = json.loads(sink.read_text(encoding="utf-8"))

    record = sup.records(_implemented(tmp_path), sup.BUILD)[0]

    shared = ("agent", "input_tokens", "output_tokens", "cache_read_tokens")
    assert {name: record[name] for name in shared} == {name: existing[name] for name in shared}
    assert "tokens_in" not in record and "tokens_out" not in record
    loaded = subprocess.run(
        [sys.executable, "-c",
         "import sys, kernel.observability.run_usage\n"
         "print([n for n, m in list(sys.modules.items()) if 'agent_telemetry' in n "
         "or 'agent-health' in str(getattr(m, '__file__', ''))])"],
        cwd=sup.ROOT, capture_output=True, encoding="utf-8", check=False)
    assert (loaded.returncode, loaded.stdout.strip()) == (0, "[]"), loaded.stderr


def test_live_step_usage_is_recorded_through_the_graph_runtime(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900c-1
    # angle: reachability
    calls = sup.fake_claude(monkeypatch, {
        "input_tokens": 7100, "output_tokens": 7400,
        "cache_creation_input_tokens": 18300, "cache_read_input_tokens": 12400})
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    step = sup.run_live_step(tmp_path, deployed, store, "claude")

    assert len(calls) == 1
    found = sup.records(FileRunStore(tmp_path / "root"), sup.BUILD)
    assert [(r["step_id"], r["agent"], r["provider"], r["model_id"], r["usage_kind"])
            for r in found] == [
        (step.id, "python-coder", "claude", "claude-opus-5-5", "live")]
    assert {name: found[0][name] for name in sup.FIELDS} == WANTED
