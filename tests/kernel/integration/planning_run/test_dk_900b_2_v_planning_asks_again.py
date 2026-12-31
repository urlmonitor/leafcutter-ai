"""DK-900b-2-v: a planning run asks again once after a damaged answer."""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

from kernel.observability import run_usage
from kernel.standalone_agent.ba import claude_host
from tests.kernel.integration.planning_run import _support as support


def _envelope(result: str, usage: dict[str, int]) -> dict:
    return {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1,
            "modelUsage": {"claude-opus-5-5": {}}, "result": result, "usage": usage}


FIRST = _envelope('{"route": "strategic", ', {
    "input_tokens": 41, "output_tokens": 43,
    "cache_creation_input_tokens": 47, "cache_read_input_tokens": 53})
SECOND = _envelope("not the asked-for object", {
    "input_tokens": 61, "output_tokens": 67,
    "cache_creation_input_tokens": 71, "cache_read_input_tokens": 73})


def test_a_planning_run_asks_again_after_one_damaged_answer(project, monkeypatch):
    # covers: DK-900b-2-v
    # angle: reachability
    envelopes = [FIRST, SECOND]
    calls: list[dict] = []

    def run(argv, **kwargs):
        calls.append({"argv": argv, "input": kwargs.get("input")})
        assert len(calls) <= 3, "the step is asked again and again"
        envelope = envelopes[min(len(calls) - 1, len(envelopes) - 1)]
        return subprocess.CompletedProcess(argv, 0, json.dumps(envelope), "")

    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))
    project.settings.write_text(
        json.dumps({"default": {"provider": "claude", "model_tier": "smart"}}),
        encoding="utf-8")

    outcome = support.start(project)

    assert len(calls) == 2
    assert "## refused_answer" not in calls[0]["input"]
    assert "## refused_answer" in calls[1]["input"]
    assert outcome.status == "failed"
    records = run_usage.read_records(project.store(), support.RUN_ID)
    assert len(records) == 2
    names = ("input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens")
    keys = ("input_tokens", "output_tokens", "cache_creation_input_tokens",
            "cache_read_input_tokens")
    for record, envelope in zip(records, envelopes):
        assert [record[name] for name in names] == [envelope["usage"][key] for key in keys]
