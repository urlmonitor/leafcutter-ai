"""DK-900b-1-xix: the list a reviewer has to tick off, and what is refused in its answer."""

# criterion: DK-900b-1-xix
from __future__ import annotations

from collections.abc import Callable
import json
from typing import Any

import pytest
import yaml

from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.review_roles import _review_support as rv

pytestmark = pytest.mark.shared_layout_mutator

TEST = f"{rv.TEST_FILE}::test_refresh"
RECORD_FILE = f"{rv.AC_ID}.yaml"
STORE = rv.ROOT / "docs" / "acceptance-criteria"
LONG = ("decision-kernel/"
        "DK-1300-build-new-ways-of-working-from-finished-parts-that-improve-e")


def _workspace(base: Any, **fields: Any) -> Any:
    """A workspace whose requirement has one criterion, two technical lines and two files."""
    ws = rv.make_workspace(base, changed=False)
    [path] = ws.rglob(RECORD_FILE)
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record.update({"it_requirements": ["The token is answered once.", "No new module."],
                   "declared_files": [{"path": rv.TARGET, "state": "existing"},
                                      {"path": rv.OTHER, "state": "existing"}], **fields})
    st.put(path, yaml.safe_dump(record, sort_keys=False))
    rv.commit(ws, "the requirement")
    st.put(ws / rv.TARGET, rv.AFTER)
    return ws


def _answers() -> list[dict[str, Any]]:
    def line(name: str, where: str = f"{rv.TARGET}:{rv.CHANGED_LINE}", test: str = "",
             why: str = "") -> dict[str, Any]:
        return {"id": name, "met": True, "where": where, "test": test, "why": why}

    return [line("C1", test=TEST), line("T1"), line("T2", why="the change adds no file"),
            line("F2", where="", why="it never names the token")]


def _ask(deployed: Any, ws: Any, checklist: Any, monkeypatch: Any, capsys: Any) -> Any:
    return rv.answer(deployed, ws, rv.assignment(rv.REVIEWER), rv.verdict(checklist=checklist),
                     monkeypatch, capsys)


def test_a_complete_list_is_accepted_and_kept(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900b-1-xix
    # angle: seam
    ws = _workspace(tmp_path)

    code, receipt, calls = _ask(deployed, ws, _answers(), monkeypatch, capsys)

    run.assert_completed(code, receipt)
    assert rv.decision(ws)["checklist"] == _answers()
    sent = json.loads(calls[0]["input"])
    assert [line["id"] for line in sent["checklist_lines"]] == ["C1", "T1", "T2", "F2"]
    assert rv.OTHER in sent["checklist_lines"][-1]["line"]
    assert "checklist_lines" in calls[0]["system"], "the protocol explains the list"


def _with(number: int, **values: Any) -> Callable[[list[dict[str, Any]]], list[dict[str, Any]]]:
    return lambda lines: [{**line, **values} if at == number else line
                          for at, line in enumerate(lines)]


REFUSED: dict[str, tuple[Any, tuple[str, ...]]] = {
    "no-list": (lambda lines: [], ("C1", "T1", "T2", "F2")),
    "a-line-missing": (lambda lines: lines[:2] + lines[3:], ("T2",)),
    "the-untouched-file-missing": (lambda lines: lines[:3], ("F2",)),
    "twice-the-same": (lambda lines: [*lines, lines[1]], ("T1",)),
    "met-and-not-met": (lambda lines: [*lines, {**lines[1], "met": False, "why": "no"}], ("T1",)),
    "a-line-nobody-asked": (lambda lines: [*lines, {**lines[1], "id": "T9"}], ("T9",)),
    "met-without-a-place": (_with(1, where=""), ("T1", "where")),
    "a-place-without-a-line": (_with(1, where=rv.TARGET), ("T1", "where")),
    "a-file-that-is-not-there": (_with(1, where="src/shop/ghost.py:1"), ("T1", "ghost")),
    "outside-the-workspace": (_with(1, where="../secret.py:1"), ("T1", "where")),
    "a-line-past-the-end": (_with(1, where=f"{rv.TARGET}:999"), ("T1", "999")),
    "a-criterion-without-a-test": (_with(0, test="", why="it is plain"), ("C1", "test")),
    "a-test-that-is-not-there": (_with(0, test=f"{rv.TEST_FILE}::test_gone"), ("C1", "test_gone")),
    "an-outcome-not-met-without-a-place": (
        _with(0, met=False, why="no test shows it", where="", test=""), ("C1", "where", "test file")),
    "not-met-without-a-reason": (_with(1, met=False, why=" "), ("T1", "why")),
    "an-untouched-file-without-a-reason": (_with(3, why=""), ("F2", "why")),
}


@pytest.mark.parametrize("name", REFUSED)
def test_a_list_that_does_not_hold_is_refused(deployed, tmp_path, monkeypatch, capsys, name):
    # covers: DK-900b-1-xix
    # angle: failure
    change, said = REFUSED[name]
    ws = _workspace(tmp_path)

    code, receipt, _ = _ask(deployed, ws, change(_answers()), monkeypatch, capsys)

    run.assert_refused(code, receipt, 4)
    assert all(word in receipt["error"] for word in said), receipt["error"]
    assert run.published(ws / "results") == []


def test_an_unmet_technical_line_may_have_no_place_yet(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900b-1-xix
    # angle: discrimination
    answers = _with(1, met=False, why="nothing does it", where="")(_answers())

    code, receipt, _ = _ask(deployed, _workspace(tmp_path), answers, monkeypatch, capsys)

    run.assert_completed(code, receipt)


def test_the_reason_is_written_before_the_judgement():
    # covers: DK-900b-1-xix
    # angle: boundary
    """A model fills the form in its order: judged first, the reason only defends the judgement."""
    schema = json.loads((STORE.parent / "product-truth/schemas/standalone-review-verdict.schema.json")
                        .read_text(encoding="utf-8"))
    names = list(schema["properties"]["checklist"]["items"]["properties"])

    assert names.index("why") < names.index("met")


def test_every_fault_of_a_list_is_named_at_once(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900b-1-xix
    # angle: boundary
    """There is one repeat only, so the reviewer has to hear everything."""
    faulty = [{**_answers()[0], "test": ""}, {**_answers()[1], "where": ""}]

    code, receipt, _ = _ask(deployed, _workspace(tmp_path), faulty, monkeypatch, capsys)

    run.assert_refused(code, receipt, 4)
    assert all(name in receipt["error"] for name in ("C1", "T1", "T2", "F2")), receipt["error"]


def test_a_clause_that_needs_no_test_may_say_why_there_is_none(
        deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900b-1-xix
    # angle: discrimination
    intent = [{"clause": "CRITERION_TOKEN is answered", "needs_test": False, "reason": "a word"}]
    ws = _workspace(tmp_path, test_intent=intent)

    code, receipt, _ = _ask(deployed, ws, _with(0, test="", why="the intent asks for no test")(
        _answers()), monkeypatch, capsys)
    run.assert_completed(code, receipt)

    code, receipt, _ = rv.answer(
        deployed, ws, rv.assignment(rv.REVIEWER), rv.verdict(
            checklist=_with(0, test="", why="")(_answers())), monkeypatch, capsys, out="results-no")
    run.assert_refused(code, receipt, 4, "C1", "test")


def test_the_lines_are_those_of_the_one_clause_parser():
    # covers: DK-900b-1-xix
    # angle: real_artifact
    """Every record of two real trees: no clause is lost or cut, no technical line is left out."""
    from kernel.standalone_agent.families.review import checklist
    from scripts.ac_store._test_intent import outcome_clauses

    seen = 0
    for folder in (LONG, "decision-kernel/DK-900-token-efficient-execution"):
        for path in sorted((STORE / folder).glob("*.yaml")):
            record = yaml.safe_load(path.read_text(encoding="utf-8"))
            clauses = outcome_clauses(record["criteria"])
            wanted = record.get("it_requirements") or []
            lines = checklist.lines(record, ())
            assert [line.text for line in lines if line.id[0] == "C"] == (
                clauses or [" ".join(record["criteria"].split())]), path.name
            assert len([line for line in lines if line.id[0] == "T"]) == (
                1 if isinstance(wanted, str) else len(wanted)), path.name
            seen += bool(clauses)
    assert seen > 50


def test_the_longest_open_record_keeps_question_and_answer_short():
    # covers: DK-900b-1-xix
    # angle: boundary
    from kernel.standalone_agent.families.review import checklist

    record = yaml.safe_load((STORE / LONG / "DK-1300a-3-i.yaml").read_text(encoding="utf-8"))
    lines = checklist.lines(record, ())
    assert len([line for line in lines if line.id[0] in "CT"]) == 27, "17 outcomes and 10 technical"

    asked = json.dumps(checklist.shown(lines), ensure_ascii=False)
    answer = json.dumps([{"id": line.id, "met": True, "where": "kernel/graphs/a/b/c/d.py:120",
                          "test": "tests/kernel/integration/build_run/a/test_b.py::" + "n" * 60,
                          "why": ""} for line in lines])
    assert len(asked) < 200 * len(lines), "a long line is shortened: the record holds it in full"
    assert len(asked) / 2 < 120_000 * 0.05 and len(answer) / 2 < 120_000 * 0.05
