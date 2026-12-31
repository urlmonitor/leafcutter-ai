"""
MODULE: unit_tests/feedback/test_bo2400d7_written_token_names.py
GOAL: Prove every newly written telemetry entry names its token counts
      input_tokens and output_tokens (BO-2400d-7).

Each test reads the appended line back from disk, so the assertions are made on
what the real emitter serialised.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_AGENT_HEALTH_DIR = _REPO_ROOT / "scripts" / "agent-health"

sys.path.insert(0, str(_AGENT_HEALTH_DIR))

from agent_telemetry import emit_agent_telemetry  # noqa: E402


def _record(**counts: int) -> dict:
    """Return a fast-lane python-coder record carrying the given token counts."""
    return {"lane": "fast", "agent": "python-coder", "duration_ms": 1200, **counts}


def _read_single_entry(sink: Path) -> dict:
    """Return the only line appended to the sink."""
    lines = sink.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    return json.loads(lines[0])


def test_entry_recorded_with_new_names_carries_the_three_counts(tmp_path):
    # covers: BO-2400d-7
    # angle: real_artifact
    sink = tmp_path / "not-there-yet" / "telemetry.jsonl"

    emit_agent_telemetry(
        _record(input_tokens=500, output_tokens=300, cache_read_tokens=100),
        sink_path=sink,
    )

    entry = _read_single_entry(sink)
    assert entry["input_tokens"] == 500
    assert entry["output_tokens"] == 300
    assert entry["cache_read_tokens"] == 100


@pytest.mark.parametrize(
    "counts",
    [
        {"input_tokens": 500, "output_tokens": 300, "cache_read_tokens": 100},
        {"tokens_in": 500, "tokens_out": 300, "cache_read_tokens": 100},
    ],
    ids=["new-names", "old-names"],
)
def test_written_entry_has_no_old_token_names(tmp_path, counts):
    # covers: BO-2400d-7
    # angle: criterion
    sink = tmp_path / "telemetry.jsonl"

    emit_agent_telemetry(_record(**counts), sink_path=sink)

    entry = _read_single_entry(sink)
    assert "tokens_in" not in entry
    assert "tokens_out" not in entry


def test_old_names_from_a_caller_are_written_under_new_names(tmp_path):
    # covers: BO-2400d-7
    # angle: criterion
    sink = tmp_path / "telemetry.jsonl"
    record = _record(tokens_in=500, tokens_out=300, cache_read_tokens=100)
    as_given = dict(record)

    emit_agent_telemetry(record, sink_path=sink)

    entry = _read_single_entry(sink)
    assert entry.get("input_tokens") == 500
    assert entry.get("output_tokens") == 300
    assert record == as_given


def test_new_input_name_wins_over_old_when_both_are_given(tmp_path):
    # covers: BO-2400d-7
    # angle: criterion
    sink = tmp_path / "telemetry.jsonl"

    emit_agent_telemetry(_record(input_tokens=700, tokens_in=650), sink_path=sink)

    entry = _read_single_entry(sink)
    assert entry["input_tokens"] == 700
    assert "tokens_in" not in entry


def test_separate_process_loading_the_emitter_by_path_writes_new_names(tmp_path):
    # covers: BO-2400d-7
    # angle: reachability
    sink = tmp_path / "telemetry.jsonl"
    program = (
        "import importlib.util, pathlib, sys\n"
        "spec = importlib.util.spec_from_file_location('emitter_by_path', sys.argv[1])\n"
        "module = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(module)\n"
        "module.emit_agent_telemetry(\n"
        "    {'lane': 'fast', 'agent': 'python-coder', 'duration_ms': 1200,\n"
        "     'tokens_in': 500, 'tokens_out': 300, 'cache_read_tokens': 100},\n"
        "    sink_path=pathlib.Path(sys.argv[2]),\n"
        ")\n"
    )

    completed = subprocess.run(
        [
            sys.executable, "-I", "-c", program,
            str(_AGENT_HEALTH_DIR / "agent_telemetry.py"), str(sink),
        ],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert completed.returncode == 0, completed.stderr
    entry = _read_single_entry(sink)
    assert entry.get("input_tokens") == 500
    assert entry.get("output_tokens") == 300


def test_ac1_written_entry_names_the_input_token_count(tmp_path):
    # covers: BO-2400d-1
    # covers: BO-2400d-7
    # angle: criterion
    sink = tmp_path / "telemetry.jsonl"

    emit_agent_telemetry(_record(tokens_in=750), sink_path=sink)

    entry = _read_single_entry(sink)
    assert "input_tokens" in entry
    assert entry["input_tokens"] == 750
    assert "tokens_in" not in entry


def test_ac1_written_entry_names_the_output_token_count(tmp_path):
    # covers: BO-2400d-1
    # covers: BO-2400d-7
    # angle: criterion
    sink = tmp_path / "telemetry.jsonl"

    emit_agent_telemetry(_record(tokens_out=420), sink_path=sink)

    entry = _read_single_entry(sink)
    assert "output_tokens" in entry
    assert entry["output_tokens"] == 420
    assert "tokens_out" not in entry
