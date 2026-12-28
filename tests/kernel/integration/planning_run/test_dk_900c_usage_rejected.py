"""DK-900c-1-i: planning's rejected replies keep the usage the call reported."""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

from kernel.observability import run_usage
from kernel.standalone_agent.ba import claude_host
from tests.kernel.integration.planning_run import _support as support

REPLY = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1,
         "modelUsage": {"claude-opus-5-5": {}}, "result": "not the asked-for object",
         "usage": {"input_tokens": 41, "output_tokens": 43,
                   "cache_creation_input_tokens": 47, "cache_read_input_tokens": 53}}


def test_rejected_planning_reply_is_counted_as_it_reported(project, monkeypatch):
    # covers: DK-900c-1-i
    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=lambda argv, **_k: subprocess.CompletedProcess(argv, 0, json.dumps(REPLY), ""),
        TimeoutExpired=subprocess.TimeoutExpired))
    project.settings.write_text(
        json.dumps({"default": {"provider": "claude", "model_tier": "smart"}}), encoding="utf-8")

    outcome = support.start(project)

    assert outcome.status == "failed"
    (record,) = run_usage.read_records(project.store(), support.RUN_ID)
    assert [record[name] for name in ("input_tokens", "output_tokens", "cache_write_tokens",
                                      "cache_read_tokens", "total_tokens")] == [41, 43, 47, 53, 184]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: A planning-route test of rejected replies. (#DK-900c-1-i)
# ====================================================================
