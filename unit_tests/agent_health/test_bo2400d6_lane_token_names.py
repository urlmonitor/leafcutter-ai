"""
MODULE: unit_tests/agent_health/test_bo2400d6_lane_token_names.py
GOAL: Prove the lane comparison counts old-name (tokens_in/tokens_out) and
      new-name (input_tokens/output_tokens) telemetry entries together, each
      token once (BO-2400d-6).

Sink lines are serialised with json.dumps directly and never through
emit_agent_telemetry: after BO-2400d-7 the emitter renames the old names, which
would empty the old-name case.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_AGENT_HEALTH_DIR = _REPO_ROOT / "scripts" / "agent-health"

sys.path.insert(0, str(_AGENT_HEALTH_DIR))

from generate_health_report import build_lane_comparison_report  # noqa: E402

_FAST_ENTRIES = [
    {"tokens_in": 500, "tokens_out": 300, "cache_read_tokens": 100},
    {"input_tokens": 2100, "output_tokens": 850, "cache_read_tokens": 0},
    {
        "input_tokens": 700,
        "tokens_in": 650,
        "output_tokens": 1400,
        "tokens_out": 1400,
        "cache_read_tokens": 50,
    },
]


def _write_sink(path: Path, lane: str, entries: list[dict]) -> Path:
    """Serialise one JSONL line per entry, tagged with the lane."""
    with open(path, "w", encoding="utf-8") as handle:
        for entry in entries:
            record = {"lane": lane, "agent": "python-coder", "duration_ms": 1000, **entry}
            handle.write(json.dumps(record) + "\n")
    return path


def test_fast_lane_counts_old_new_and_both_name_entries_once(tmp_path):
    # covers: BO-2400d-6
    # angle: criterion
    sink = _write_sink(tmp_path / "telemetry.jsonl", "fast", _FAST_ENTRIES)

    fast = build_lane_comparison_report(sink)["fast"]

    assert fast["count"] == 3
    assert fast.get("total_input_tokens") == 3300
    assert fast.get("total_output_tokens") == 2550
    assert fast["total_cache_read_tokens"] == 150
    assert fast["avg_total_tokens"] == 2000


def test_report_has_no_old_total_fields(tmp_path):
    # covers: BO-2400d-6
    # angle: criterion
    sink = _write_sink(tmp_path / "telemetry.jsonl", "fast", _FAST_ENTRIES)

    fast = build_lane_comparison_report(sink)["fast"]

    assert fast["count"] == 3
    assert "total_tokens_in" not in fast
    assert "total_tokens_out" not in fast


def test_new_name_wins_per_count_even_at_zero(tmp_path):
    # covers: BO-2400d-6
    # angle: criterion
    sink = _write_sink(
        tmp_path / "telemetry.jsonl",
        "heavy",
        [{"input_tokens": 0, "tokens_in": 650, "tokens_out": 200, "cache_read_tokens": 0}],
    )

    heavy = build_lane_comparison_report(sink)["heavy"]

    assert heavy.get("total_input_tokens") == 0
    assert heavy.get("total_output_tokens") == 200
    assert heavy["avg_total_tokens"] == 200


def test_weekly_health_cli_shows_lane_average_over_mixed_names(tmp_path):
    # covers: BO-2400d-6
    # angle: reachability
    sink = _write_sink(tmp_path / "telemetry.jsonl", "fast", _FAST_ENTRIES)

    completed = subprocess.run(
        [
            sys.executable,
            str(_AGENT_HEALTH_DIR / "weekly_health.py"),
            "--telemetry", str(sink),
            "--no-gh",
            "--weeks", "1",
            "--format", "json",
        ],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )

    assert completed.returncode == 0, completed.stderr
    fast = json.loads(completed.stdout)["lane"]["lanes"]["fast"]
    assert fast["count"] == 3
    assert fast["avg_total_tokens"] == 2000
