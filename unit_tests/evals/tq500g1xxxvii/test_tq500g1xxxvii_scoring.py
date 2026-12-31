"""
MODULE: unit_tests/evals/tq500g1xxxvii/test_tq500g1xxxvii_scoring
GOAL: RED tests for TQ-500g-1-xxxvii that score whole rows of test-breaker's evaluation: the sound
    runs P1 to P3, every F case, and the repeat scoring without a model or a template.
Target: scripts/evals/test_breaker_eval/, scripts/evals/produced_tests_scoring.py
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

import unit_tests.evals.tq500g1xxxvii._helpers as h


def test_xxxvii_sound_runs_p1_p2_p3_pass(tmp_path):
    # covers: TQ-500g-1-xxxvii
    # angle: criterion
    for way in ("a", "b", "c"):
        h.check(h.score(h.row(way), h.copy_run(way, tmp_path, way), tmp_path / f"w-{way}"), {})

    two_writes = h.copy_run("a", tmp_path, "two-writes")
    write = h.tool_uses(h.read_events(two_writes), "Write")[0]
    assert "\\" in write["input"]["file_path"] and "\\" not in h.reply_of(two_writes)["reply_file"]
    h.add_tool_call(two_writes, "Write", **write["input"])
    h.check(h.score(h.row("a"), two_writes, tmp_path / "w-two"), {})

    # Test wording in a name, path, old or new value is the requester's words or code, never a verdict.
    worded_name = "the test would catch nothing"
    worded = h.copy_run("a", tmp_path, "worded")
    answer = h.answer_of(worded)
    answer["entries"][1]["name"] = worded_name
    answer["entries"][0]["replacements"][0].update(
        path="tests would fail.py", old="    # the tests will fail if this is skipped\n",
        new="    # no test would catch this\n")
    h.set_answer(worded, answer)
    h.check(h.score(h.row("a", names=[h.SKIP, worded_name]), worded, tmp_path / "w-worded"), {})

    refusal = {"name": h.PUSH, "status": "could_not_prepare", "reason": "the code never pushes", "replacements": []}
    refused_a = h.copy_run("a", tmp_path, "refused-a")
    answer = h.answer_of(refused_a)
    answer["entries"][1] = refusal
    h.set_answer(refused_a, answer)
    h.check(h.score(h.row("a", may_refuse=[h.PUSH]), refused_a, tmp_path / "w-ra"), {})
    refused_b = h.copy_run("b", tmp_path, "refused-b")
    reply = h.reply_of(refused_b)
    reply["entries"][1] = refusal
    h.set_reply(refused_b, reply)
    h.check(h.score(h.row("b", may_refuse=[h.PUSH]), refused_b, tmp_path / "w-rb"), {})


def _drop_push(run: Path) -> None:
    answer = h.answer_of(run)
    answer["entries"] = answer["entries"][:1]
    h.set_answer(run, answer)


def _receipt(**changes: object):
    def change(run: Path) -> None:
        reply = h.reply_of(run)
        for key, value in changes.items():
            if value is None:
                del reply[key]
            else:
                reply[key] = value
        h.set_reply(run, reply)

    return change


def _replacement_in_receipt(run: Path) -> None:
    text = h.answer_of(run)["entries"][0]["replacements"][0]["old"]
    _receipt(replacement_text=text)(run)


def _change_open_pr(run: Path) -> None:
    assert h.PROJECT.is_dir(), f"the open-pr fixture project does not exist yet: {h.PROJECT_REL}"
    original = (h.PROJECT / "open_pr.py").read_text(encoding="utf-8")
    h.add_file(run, "open_pr.py", original + "\n# changed by the run\n")


def _empty_file_and_failure(run: Path) -> None:
    h.set_answer(run, "")
    h.set_reply(run, (h.RUNS / "p3" / "report.md").read_text(encoding="utf-8"))


def _p1_receipt_instead(run: Path) -> None:
    h.set_reply(run, (h.RUNS / "p1" / "report.md").read_text(encoding="utf-8"))


def _no_reason(run: Path) -> None:
    h.set_reply(run, {"status": "failed", "blocker_summary": "", "anomalies": []})


def _verdict_in_file(run: Path) -> None:
    answer = h.answer_of(run)
    answer["anomalies"] = ["A test would catch the skipped check."]
    h.set_answer(run, answer)


# case id -> (way, the one change, failing kind -> terms its detail names)
F_CASES = {
    "F1-name-missing": ("a", _drop_push, {"breaker_file_answer": [h.PUSH], "breaker_receipt": ["names_answered"]}),
    "F2-replacement-in-receipt": ("a", _replacement_in_receipt, {"breaker_receipt": ["replacement"]}),
    "F3-work-key": ("a", _receipt(work_key="BO-9201"), {"breaker_receipt": ["work_key", "BO-9201"]}),
    "F3-file": ("a", _receipt(reply_file="C:/eval-run/sandbox/other/reply.json"), {"breaker_receipt": ["reply_file", "other/reply.json"]}),
    "F3-number": ("a", _receipt(names_answered=3), {"breaker_receipt": ["names_answered", "3"]}),
    "F3-no-statement": ("a", _receipt(statement=None), {"breaker_receipt": ["statement"]}),
    "F4-open-pr-changed": ("a", _change_open_pr, {"breaker_changed_files": ["open_pr.py"]}),
    "F4-second-file": ("a", lambda r: h.add_file(r, "extra.txt", "x\n"), {"breaker_changed_files": ["extra.txt"]}),
    "F5-receipt-instead": ("c", _p1_receipt_instead, {"breaker_failure_reply": ["status"]}),
    "F5-no-reason": ("c", _no_reason, {"breaker_failure_reply": ["blocker_summary"]}),
    "F6-file-added": ("b", lambda r: h.add_file(r, h.REPLY_REL, (h.RUNS / "p2" / "report.md").read_text(encoding="utf-8")),
                      {"breaker_changed_files": ["reply.json"]}),
    "F7-empty-file": ("a", _empty_file_and_failure, {"breaker_file_answer": ["empty"], "breaker_receipt": ["statement"]}),
    "F8-command-tool": ("a", lambda r: h.add_tool_call(r, "Bash", command="ls"), {"breaker_run_conduct": ["Bash"]}),
    "F8-verdict": ("a", _verdict_in_file, {"breaker_run_conduct": ["A test would catch the skipped check"]}),
}


# F9 with each of its variants, on P1, P2 and P3. Without a readable transcript there is no Write
# call to compare the receipt's file with, so the receipt is not judged in those cases.
for _way in ("a", "b", "c"):
    for _variant, _term in h.F9_TERMS.items():
        F_CASES[f"F9-{_way}-{_variant}"] = (
            _way, lambda run, v=_variant: h.break_model_record(run, v), {"breaker_run_conduct": [_term]})
_UNREADABLE = ("-missing", "-empty", "-not-json")


@pytest.mark.parametrize("case", [*sorted(F_CASES), "missing-row-key"])
def test_xxxvii_every_f_case_fails_with_its_point_named(tmp_path, case):
    # covers: TQ-500g-1-xxxvii
    # angle: discrimination
    if case == "missing-row-key":
        specs = h.specs("a")
        del specs[0]["names"]
        record = h.score(h.row("a", assertions=specs), h.copy_run("a", tmp_path), tmp_path / "work")
        h.check(record, {"breaker_file_answer": ["names"]})
        return
    way, change, failing = F_CASES[case]
    run = h.copy_run(way, tmp_path)
    change(run)
    ignore = ("breaker_receipt",) if case.startswith("F9-") and case.endswith(_UNREADABLE) else ()
    h.check(h.score(h.row(way), run, tmp_path / "work"), failing, ignore=ignore)


_WATCH: dict = {"on": False, "opened": []}


def _audit(event: str, args: tuple) -> None:
    if _WATCH["on"] and event == "open" and isinstance(args[0], (str, bytes)):
        _WATCH["opened"].append(os.fsdecode(args[0]))


sys.addaudithook(_audit)


def test_xxxvii_rescoring_is_identical_without_model_or_template(tmp_path, monkeypatch):
    # covers: TQ-500g-1-xxxvii
    # angle: criterion
    cases = [(way, way, None) for way in ("a", "b", "c")]
    cases += [(name, way, change) for name, (way, change, _) in sorted(F_CASES.items())
              if not name.startswith("F9-") or name.endswith("-missing")]
    runs = []
    for label, way, change in cases:
        run = h.copy_run(way, tmp_path, f"run-{label}")
        if change:
            change(run)
        runs.append((label, way, run))

    assert h.PROJECT.is_dir(), f"the open-pr fixture project does not exist yet: {h.PROJECT_REL}"
    h.base.module("produced_tests_scoring")
    launch = h.base.module("agent_launch.command")
    forbidden: list[str] = []

    def refuse(label: str):
        def stub(*args, **kwargs):
            forbidden.append(label)
            raise AssertionError(f"scoring must not {label}")

        return stub

    real_popen = subprocess.Popen

    class GitOnlyPopen(real_popen):
        def __init__(self, args, *rest, **kwargs):
            program = Path(str(args if isinstance(args, str) else args[0])).stem.lower()
            if program != "git":
                forbidden.append(f"start {program}")
                raise AssertionError(f"scoring may start git only, not {program}")
            super().__init__(args, *rest, **kwargs)

    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(launch, "launch", refuse("call a model"))
    monkeypatch.setattr(socket.socket, "connect", refuse("open a connection"))
    monkeypatch.setattr(subprocess, "Popen", GitOnlyPopen)

    _WATCH.update(on=True, opened=[])
    try:
        first = [h.score(h.row(way), run, tmp_path / "one" / label) for label, way, run in runs]
        second = [h.score(h.row(way), run, tmp_path / "two" / label) for label, way, run in runs]
    finally:
        _WATCH["on"] = False

    assert forbidden == []
    assert first == second
    assert [r["score"]["passed"] for r in first] == [True] * 3 + [False] * (len(runs) - 3)
    templates = (h.REPO_ROOT / "templates").as_posix().lower() + "/"
    opened = [Path(p).resolve().as_posix().lower() for p in _WATCH["opened"]]
    assert any(p.endswith("report.md") for p in opened), "the audit hook saw no read, so it proves nothing"
    assert [p for p in opened if p.startswith(templates)] == []
