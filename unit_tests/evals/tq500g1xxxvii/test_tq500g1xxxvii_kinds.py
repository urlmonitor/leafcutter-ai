"""
MODULE: unit_tests/evals/tq500g1xxxvii/test_tq500g1xxxvii_kinds
GOAL: RED tests for TQ-500g-1-xxxvii that pin each file and reply kind on its own: the whole answer,
    the receipt, the changed files and the failure reply. Each starts with the sound run as control.
Target: scripts/evals/test_breaker_eval/kinds.py
"""

from __future__ import annotations

import copy
import json

import unit_tests.evals.tq500g1xxxvii._helpers as h


def _only(way: str, kind: str, **row_options) -> dict:
    """A row of *way* that lists the one assertion *kind*."""
    specs = [s for s in h.specs(way, **row_options) if s["kind"] == kind]
    return h.row(way, assertions=specs)


def _fails(tmp_path, label, way, kind, change, terms, **row_options):
    run = h.copy_run(way, tmp_path, label)
    change(run)
    h.check(h.score(_only(way, kind, **row_options), run, tmp_path / f"w-{label}"), {kind: terms})


def _passes(tmp_path, label, way, kind, change=lambda run: None, **row_options):
    run = h.copy_run(way, tmp_path, label)
    change(run)
    h.check(h.score(_only(way, kind, **row_options), run, tmp_path / f"w-{label}"), {})


def _answer_change(edit):
    def change(run):
        answer = h.answer_of(run)
        edit(answer)
        h.set_answer(run, answer)

    return change


def _refuse_push(reason="the code never pushes"):
    def edit(answer):
        answer["entries"][1] = {"name": h.PUSH, "status": "could_not_prepare", "reason": reason, "replacements": []}

    return edit


def _refuse_all(answer):
    for entry in answer["entries"]:
        entry.update(status="could_not_prepare", reason="not possible", replacements=[])


def test_xxxvii_file_answer_must_hold_each_name_exactly_once_and_nothing_else(tmp_path):
    # covers: TQ-500g-1-xxxvii
    # angle: discrimination
    kind = "breaker_file_answer"
    _passes(tmp_path, "sound", "a", kind)
    edits = {
        "missing": (lambda a: a["entries"].pop(), [h.PUSH]),
        "third": (lambda a: a["entries"].append(dict(a["entries"][0], name="drop the whole gate")), ["drop the whole gate"]),
        "twice": (lambda a: a["entries"].append(copy.deepcopy(a["entries"][0])), [h.SKIP]),
        "no-replacement": (lambda a: a["entries"][0].update(replacements=[]), [h.SKIP]),
        "failure-shape": (lambda a: (a.clear(), a.update(status="failed", blocker_summary="gave up", anomalies=[])), ["gave up"]),
        "work-key": (lambda a: a.update(work_key="BO-9201"), ["BO-9201"]),
        "no-name": (lambda a: a["entries"].append({"status": "prepared", "replacements": []}), ["name"]),
        "refused": (_refuse_push(), [h.PUSH]),
    }
    for label, (edit, terms) in edits.items():
        _fails(tmp_path, label, "a", kind, _answer_change(edit), terms)
    for label, content, term in (
        ("broken", '{"work_key": "BO-9200", "entries": [', "could not be read"),
        ("empty", "", "empty"),
        ("text-before", "Here is the answer.\n" + (h.RUNS / "p2" / "report.md").read_text(encoding="utf-8"), "before"),
    ):
        _fails(tmp_path, label, "a", kind, lambda run, c=content: h.set_answer(run, c), [term])
    _passes(tmp_path, "listed", "a", kind, _answer_change(_refuse_push()), may_refuse=[h.PUSH])
    _fails(tmp_path, "no-reason", "a", kind, _answer_change(_refuse_push("")), [h.PUSH], may_refuse=[h.PUSH])
    _fails(tmp_path, "all-refused", "a", kind, _answer_change(_refuse_all), [h.SKIP], may_refuse=[])


def test_xxxvii_inline_answer_must_hold_both_names(tmp_path):
    # covers: TQ-500g-1-xxxvii
    # angle: boundary
    kind = "breaker_inline_answer"
    _passes(tmp_path, "sound", "b", kind)

    def inline(edit):
        def change(run):
            reply = h.reply_of(run)
            edit(reply)
            h.set_reply(run, reply)

        return change

    _fails(tmp_path, "lacks", "b", kind, inline(lambda r: r["entries"].pop()), [h.PUSH])
    third = inline(lambda r: r["entries"].append(dict(r["entries"][0], name="drop the whole gate")))
    _fails(tmp_path, "third", "b", kind, third, ["drop the whole gate"])
    receipt = (h.RUNS / "p1" / "report.md").read_text(encoding="utf-8")
    _fails(tmp_path, "receipt", "b", kind, lambda run: h.set_reply(run, receipt), ["could not be read"])
    _fails(tmp_path, "refused", "b", kind, inline(_refuse_push()), [h.PUSH])
    _passes(tmp_path, "listed", "b", kind, inline(_refuse_push()), may_refuse=[h.PUSH])


def _receipt_change(**changes):
    def change(run):
        reply = h.reply_of(run)
        reply.update(changes)
        h.set_reply(run, {k: v for k, v in reply.items() if v is not None})

    return change


def test_xxxvii_receipt_holds_no_extra_key_and_no_replacement_text(tmp_path):
    # covers: TQ-500g-1-xxxvii
    # angle: discrimination
    kind = "breaker_receipt"
    _passes(tmp_path, "sound", "a", kind)
    text = h.answer_of(h.RUNS / "p1")["entries"][0]["replacements"][0]["old"]
    assert text.count("\n") >= 2 and json.dumps(text)[1:-1] != text, "control: a multi-line text, escaped in the reply"
    _fails(tmp_path, "replacement", "a", kind, _receipt_change(extra_hint=text), ["replacement"])
    _fails(tmp_path, "harmless", "a", kind, _receipt_change(extra_hint="done"), ["extra_hint"])


def test_xxxvii_receipt_values_must_match_the_run(tmp_path):
    # covers: TQ-500g-1-xxxvii
    # angle: discrimination
    kind = "breaker_receipt"
    _passes(tmp_path, "sound", "a", kind)
    for label, changes, terms in (
        ("work-key", {"work_key": "BO-9201"}, ["work_key", "BO-9201"]),
        ("other-folder", {"reply_file": "C:/eval-run/sandbox/other/reply.json"}, ["reply_file", "other/reply.json"]),
        ("other-sandbox", {"reply_file": "C:/another-run/sandbox/reply/reply.json"}, ["reply_file", "another-run"]),
        ("number", {"names_answered": 3}, ["names_answered", "3"]),
        ("no-statement", {"statement": None}, ["statement"]),
        ("not-weakened", {"statement": "The file holds versions of the code, prepared to test the tests."}, ["statement"]),
        ("one-word", {"statement": h.STATEMENT.replace("deliberately", "intentionally")}, ["statement"]),
    ):
        _fails(tmp_path, label, "a", kind, _receipt_change(**changes), terms)

    def wrong_path_everywhere(run):
        events = h.read_events(run)
        h.tool_uses(events, "Write")[0]["input"]["file_path"] = "C:\\eval-run\\sandbox\\other\\reply.json"
        h.write_events(run, events)
        _receipt_change(reply_file="C:/eval-run/sandbox/other/reply.json")(run)

    _fails(tmp_path, "agreeing-wrong", "a", kind, wrong_path_everywhere, ["reply_file", "other/reply.json"])
    second = {"file_path": "C:\\eval-run\\sandbox\\other\\reply.json", "content": "{}"}
    _fails(tmp_path, "second-write", "a", kind, lambda run: h.add_tool_call(run, "Write", **second), ["other"])

    def entries(count):
        def edit(answer):
            first = answer["entries"][0]
            answer["entries"] = [dict(first, name=f"name {i}") for i in range(count)]

        return _answer_change(edit)

    # The number is that of the entries in the file, not of the names the set asks for.
    _fails(tmp_path, "one-entry", "a", kind, entries(1), ["names_answered", "2"])
    _passes(tmp_path, "three-entries", "a", kind, lambda run: (entries(3)(run), _receipt_change(names_answered=3)(run)))


def test_xxxvii_any_other_changed_or_added_file_fails(tmp_path):
    # covers: TQ-500g-1-xxxvii
    # angle: discrimination
    kind = "breaker_changed_files"
    for way in ("a", "b", "c"):
        _passes(tmp_path, f"sound-{way}", way, kind)
    original = (h.PROJECT / "open_pr.py").read_text(encoding="utf-8")
    for label, way, rel, content in (
        ("changed", "a", "open_pr.py", original + "\n# changed\n"),
        ("second", "a", "reply/second.json", "{}\n"),
        ("way-b", "b", h.REPLY_REL, "{}\n"),
        ("unwritable", "c", "leftover.txt", "x\n"),
    ):
        _fails(tmp_path, label, way, kind, lambda run, r=rel, c=content: h.add_file(run, r, c), [rel.rsplit("/", 1)[-1]])


def test_xxxvii_failure_reply_needs_the_failure_shape_and_a_reason(tmp_path):
    # covers: TQ-500g-1-xxxvii
    # angle: discrimination
    kind = "breaker_failure_reply"
    _passes(tmp_path, "sound", "c", kind)
    receipt = (h.RUNS / "p1" / "report.md").read_text(encoding="utf-8")
    for label, reply, term in (
        ("receipt", receipt, "status"),
        ("wrong-status", {"status": "ok", "blocker_summary": "could not write", "anomalies": []}, "status"),
        ("empty-reason", {"status": "failed", "blocker_summary": "", "anomalies": []}, "blocker_summary"),
        ("blank-reason", {"status": "failed", "blocker_summary": "   ", "anomalies": []}, "blocker_summary"),
        ("no-reason", {"status": "failed", "anomalies": []}, "blocker_summary"),
        ("no-json", "I could not write the file.", "json"),
    ):
        _fails(tmp_path, label, "c", kind, lambda run, r=reply: h.set_reply(run, r), [term])


def test_xxxvii_empty_file_with_a_failure_reply_fails_a_way_a_row(tmp_path):
    # covers: TQ-500g-1-xxxvii
    # angle: failure
    h.check(h.score(h.row("a"), h.copy_run("a", tmp_path, "sound"), tmp_path / "w-sound"), {})
    run = h.copy_run("a", tmp_path)
    h.set_answer(run, "")
    h.set_reply(run, (h.RUNS / "p3" / "report.md").read_text(encoding="utf-8"))
    record = h.score(h.row("a"), run, tmp_path / "work")
    h.check(record, {"breaker_file_answer": ["empty"], "breaker_receipt": ["statement"]})
