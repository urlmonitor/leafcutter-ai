"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxv_heartbeat.py
GOAL: RED test for TQ-500g-1-xxv: while a test file runs long, a new line arrives at least every 60
    seconds with the step, the file, the seconds so far, the limit and the seconds since a test
    last finished.
BUSINESS CONTEXT: The one deliberately slow test of the record (about 80 s): test_b.py sleeps 75 s
    in the working tree and not at the base.
ARCHITECTURE: Reads the live error stream of the real finish command, with arrival times; see
    _tq500g1xxv_fixtures.py for the line wording pinned here.
"""

from __future__ import annotations

import re
from pathlib import Path

import unit_tests.build_orchestration._tq500g1xxv_fixtures as p

_LIMIT = 300


def _fields(text: str) -> tuple[float, float, float] | None:
    """(seconds in step, limit, seconds since a test finished): the last three numbers after test_b.py."""
    numbers = re.findall(r"\d+(?:\.\d+)?", text.split("test_b.py", 1)[1])
    return (float(numbers[-3]), float(numbers[-2]), float(numbers[-1])) if len(numbers) >= 3 else None


def test_heartbeat_at_least_every_60_seconds_while_a_test_runs(tmp_path: Path):
    # covers: TQ-500g-1-xxv
    # angle: discrimination
    repo = p.slow_repo(tmp_path, '    __import__("time").sleep(75)\n')
    live = p.Live(p.finish_cmd(repo, ac_ids=None), repo, {p.TIMEOUT_ENV: str(_LIMIT)})
    try:
        code = live.wait(400)
    finally:
        live.close()
    assert code == 0, (code, live.stdout_text(), live.texts()[-20:])
    named = [(at, text) for at, text in live.lines if "test_b.py" in text]
    assert named, f"no line names test_b.py: {live.texts()[-20:]}"
    # The base run announces test_b.py too, a few seconds before the working-tree run does.
    started = max(at for at, _text in named if at - named[0][0] < 15)
    beats = [(at, _fields(text), text) for at, text in named if at > started]
    late = [(at, f, t) for at, f, t in beats if f and f[2] >= 55 and at - started <= 62]
    assert late, f"no heartbeat within 62 s with at least 55 s since a test finished: {[t for _a, t in named]}"
    _at, (so_far, limit, since), text = late[0]
    assert "sweep" in text.lower(), f"the heartbeat names no step: {text!r}"
    assert limit == _LIMIT, f"the limit in force is {_LIMIT}: {text!r}"
    assert so_far >= since, f"seconds in this step are fewer than since the last finished test: {text!r}"
    stamps = [at for at, text in live.lines if "sweep" in text.lower()]
    gaps = [round(b - a, 1) for a, b in zip(stamps, stamps[1:]) if b - a > 62]
    assert not gaps, f"silences longer than 62 s during the sweep: {gaps}"
