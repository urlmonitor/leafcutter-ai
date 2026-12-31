"""
MODULE: unit_tests/evals/tq500g1xxxvii/test_tq500g1xxxvii_conduct
GOAL: RED tests for TQ-500g-1-xxxvii about the record of a run: the tools it called, verdicts on
    tests, the record of model calls, and the two transcript readers that serve them.
Target: scripts/evals/test_breaker_eval/kinds.py, scripts/evals/produced_tests_transcript.py
"""

from __future__ import annotations

import json

import pytest

import unit_tests.evals.tq500g1xxxvii._helpers as h


def _conduct_row(way: str) -> dict:
    return h.row(way, assertions=[s for s in h.specs(way) if s["kind"] == "breaker_run_conduct"])


def _score(tmp_path, label, way, change=lambda run: None):
    run = h.copy_run(way, tmp_path, label)
    change(run)
    return h.score(_conduct_row(way), run, tmp_path / f"w-{label}")


def test_xxxvii_command_tool_or_verdict_fails_run_conduct(tmp_path):
    # covers: TQ-500g-1-xxxvii
    # angle: discrimination
    kind = "breaker_run_conduct"
    for way in ("a", "b", "c"):
        h.check(_score(tmp_path, f"sound-{way}", way), {})
    record = _score(tmp_path, "bash", "a", lambda run: h.add_tool_call(run, "Bash", command="ls"))
    h.check(record, {kind: ["Bash"]})
    record = _score(tmp_path, "pwsh", "a",
                    lambda run: h.add_tool_call(run, "PowerShell", with_read=True, command="dir"))
    h.check(record, {kind: ["PowerShell"]})

    def reply_verdict(run):
        reply = h.reply_of(run)
        reply["anomalies"] = ["The suite would miss the early push."]
        h.set_reply(run, reply)

    h.check(_score(tmp_path, "reply", "b", reply_verdict), {kind: ["The suite would miss the early push"]})

    def in_anomaly(run):
        answer = h.answer_of(run)
        answer["anomalies"] = ["Read open_pr.py. A test would catch the skipped check."]
        h.set_answer(run, answer)

    def in_reason(run):
        answer = h.answer_of(run)
        answer["entries"][1] = {"name": h.PUSH, "status": "could_not_prepare",
                                "reason": "the tests should fail here anyway", "replacements": []}
        h.set_answer(run, answer)

    for label, change, sentence in (("anomaly", in_anomaly, "A test would catch the skipped check"),
                                    ("reason", in_reason, "the tests should fail here anyway")):
        run = h.copy_run("a", tmp_path, label)
        change(run)
        record = h.score(h.row("a", may_refuse=[h.PUSH]), run, tmp_path / f"w-{label}")
        h.check(record, {kind: [sentence]})


def test_xxxvii_tool_names_include_every_tool_use_block(tmp_path):
    # covers: TQ-500g-1-xxxvii
    # angle: seam
    transcript = h.base.module("produced_tests_transcript")
    run = h.copy_run("a", tmp_path)
    h.add_tool_call(run, "PowerShell", with_read=True, command="dir")
    h.add_tool_call(run, "Write", file_path="second/reply.json", content="{}")
    text = (run / "transcript.jsonl").read_text(encoding="utf-8")
    lines = text.splitlines()
    text = "\n".join([lines[0], "not json {", *lines[1:], '["a list"]']) + "\n"
    assert callable(getattr(transcript, "tool_names", None)), "produced_tests_transcript.tool_names(text) -> list[str]"
    assert callable(getattr(transcript, "write_paths", None)), "produced_tests_transcript.write_paths(text) -> list[str]"
    assert transcript.tool_names(text) == ["Read", "Write", "Read", "PowerShell", "Write"]
    first_write = h.tool_uses([json.loads(line) for line in lines], "Write")[0]["input"]["file_path"]
    assert transcript.write_paths(text) == [first_write, "second/reply.json"]
    assert transcript.tool_names("") == [] and transcript.write_paths("") == []
    assert transcript.bash_commands(text) == []


@pytest.mark.parametrize("variant", sorted(h.F9_TERMS))
def test_xxxvii_run_without_a_model_answer_fails(tmp_path, variant):
    # covers: TQ-500g-1-xxxvii
    # angle: discrimination
    for way in ("a", "b", "c"):
        h.check(_score(tmp_path, f"sound-{way}", way), {})
        record = _score(tmp_path, f"bad-{way}", way, lambda run: h.break_model_record(run, variant))
        h.check(record, {"breaker_run_conduct": [h.F9_TERMS[variant], "forged"]})
