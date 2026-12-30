"""A stubbed claude for the DK-900b-2-vii tests: one envelope per call, after triage and classify.

The strategic route calls triage, then classify, then the first author. With "nothing needed" from
classify that author is the product owner; with "mock data only" it is the dataset author.
"""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest
import yaml

from kernel.standalone_agent.ba import claude_host
from tests.kernel.integration.planning_run import _answers

REQUEST = "Let a shopper be told when a sold out plant is back."
TRIAGE: dict[str, object] = {"route": "strategic", "existing_acs": [], "parent_l1_id": None,
                             "rationale": "x", "anomalies": []}
CLASSIFY = _answers.classification(_answers.NOTHING, REQUEST)


def reply(output: dict, contents: dict[str, str] | None = None) -> dict:
    """A planning role's answer: what it reports and the complete text of each file."""
    return {"output": output, "contents": contents or {}}


BEFORE_THE_AUTHOR = [reply(TRIAGE), reply(CLASSIFY)]


def usage(number: int) -> dict[str, int]:
    return {"input_tokens": 100 * number + 1, "output_tokens": 10 * number + 2,
            "cache_creation_input_tokens": 5 * number + 3,
            "cache_read_input_tokens": 7 * number + 4}


def envelope(reply: dict, number: int) -> dict:
    return {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1,
            "modelUsage": {"claude-opus-5-5": {}}, "result": json.dumps(reply),
            "usage": usage(number)}


def record(ac_id: str, level: str, **extra) -> dict:
    data = {"id": ac_id, "title": "A title", "component": "ux-prototyping",
            "components": ["ux_prototyping"], "level": level, "status": "active",
            "readiness": "draft", "priority": "medium", "work_status": "todo",
            "origin_agent": "product-owner", "created": "2026-12-29",
            "criteria": "Given a shopper\nWhen x\nThen y", "depends_on": []}
    data.update(extra)
    return data


def answer(*records: dict, names: dict[str, str] | None = None) -> dict:
    """The product owner's answer: the files and the list naming them."""
    files = {(names or {}).get(r["id"], f"{r['id']}.yaml"):
             yaml.safe_dump(r, sort_keys=False) for r in records}
    return reply({"files": sorted(files), "anomalies": []}, files)


def good() -> dict:
    return answer(record("UXP-1000", "L0"))


def foreign(field: str = "bogus_field") -> dict:
    return answer(record("UXP-1000", "L0", **{field: 1}))


def model(argv: list) -> str:
    return argv[argv.index("--model") + 1]


def drive(project, monkeypatch, answers, *, on_call=None, allowance=None,
           before=None, step="author_po"):
    """Stub claude with one envelope per call after triage and classify. Return the calls."""
    envelopes = [envelope(a, i + 1) for i, a in enumerate([*(before or BEFORE_THE_AUTHOR), *answers])]
    calls: list[dict] = []

    def run(argv, **kwargs):
        calls.append({"argv": list(argv), "input": kwargs.get("input")})
        if len(calls) > 5:  # not an assert: a step that repeats any error would repeat that too
            pytest.fail("the step is asked again and again")
        if on_call:
            on_call(len(calls))
        envelope = envelopes[min(len(calls) - 1, len(envelopes) - 1)]
        return subprocess.CompletedProcess(argv, 0, json.dumps(envelope), "")

    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))
    settings = {"default": {"provider": "claude", "model_tier": "smart"}}
    if allowance:
        settings["steps"] = {step: {"allowance_tokens": allowance}}
    project.settings.write_text(json.dumps(settings), encoding="utf-8")
    return calls
