"""DK-900d-2-v: the test designer answers with the contents of its fields; code writes them."""

from __future__ import annotations

from datetime import date
import json

import pytest
import yaml

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import (
    assert_completed, assert_refused, published,
)

A, B = st.L2_IDS
CODE = "src/shop/availability.py"
OWNED = ["test_spec", "test_design_opened_files", "file_findings", "file_findings_opened_files"]
#: Words that broke the YAML the model wrote itself (gr-plan-44367959).
HARD = "It says: a, b {c} # d, 'e' \"f\" - and\nnever ends: größer"
#: How a person may have written a record: comments, quotes, a folded text, flow lists.
BY_HAND = """# written by hand
id: {id}   # the id
title: 'It''s "quoted"'
"""


def finding(**values) -> dict:
    return {"file": CODE, "verdict": "consistent", "line_range": None, "found_in": None,
            "reason": "It holds the behaviour.", **values}


def answer(**per_record) -> dict:
    """One valid answer over both records; ``per_record`` changes the first one."""
    entries = []
    for ac_id in (A, B):
        entries.append({
            "id": ac_id, "test_spec": checks.design()["test_spec"],
            "test_design_opened_files": [CODE], "file_findings": [finding()],
            "file_findings_opened_files": [CODE]})
    entries[0].update(per_record)
    return {"records": entries, "anomalies": ["noted"]}


def call(deployed, ws, reply: dict, monkeypatch, capsys):
    return real.call(deployed, ws, st.DESIGNER, real.shop_inputs(ws, st.DESIGNER),
                     json.dumps(reply), monkeypatch, capsys)


def raw(ws, ac_id: str = A) -> bytes:
    return (ws / st.STORE / f"{ac_id}.yaml").read_bytes()


def put_raw(ws, text: bytes) -> None:
    (ws / st.STORE / f"{A}.yaml").write_bytes(text)
    st._put_pre_pass(ws)


def _without_owned(text: str) -> str:
    """The record's text without the lines of the owned fields and the authorship mark."""
    kept, own = [], False
    for line in text.splitlines(keepends=True):
        if line[:1] not in (" ", "-", "#", "\r", "\n"):
            own = line.split(":")[0] in (*OWNED, "test_design_authorship")
        elif line[:1] == "#":
            own = False
        if not own:
            kept.append(line)
    return "".join(kept)


@pytest.mark.parametrize("ending", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("old", ["", "test_spec: null\nfile_findings: []\n"], ids=["new", "replaced"])
def test_every_other_byte_of_the_record_stays(
    deployed, tmp_path, monkeypatch, capsys, ending, old,
):
    # covers: DK-900d-2-v
    # angle: real_artifact
    ws = real.shop(tmp_path, st.DESIGNER)
    rest = {k: v for k, v in st.stored(ws, A).items() if k not in ("id", "title")}
    text = (BY_HAND.format(id=A) + old + "# a remark between fields\n"
            + yaml.safe_dump(rest, sort_keys=False, default_flow_style=None, width=60)
            + "notes: >-\n  folded   text\n  of a person\n\n# the last remark\n")
    before = text.replace("\n", ending)
    put_raw(ws, before.encode("utf-8"))

    code, receipt, _, _ = call(deployed, ws, answer(), monkeypatch, capsys)

    assert_completed(code, receipt)
    after = (ws / "results" / f"{A}.yaml").read_bytes().decode("utf-8")
    assert _without_owned(after) == _without_owned(before)
    assert ("\r\n" in after) == (ending == "\r\n") and after.count("\n") == after.count(ending)
    data = yaml.safe_load(after)
    assert data["test_spec"] == answer()["records"][0]["test_spec"]
    assert data["file_findings"] == [finding(decision=None)]


def test_words_that_broke_the_models_own_yaml_arrive_as_they_are(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-900d-2-v
    # angle: discrimination
    ws = real.shop(tmp_path, st.DESIGNER)
    hard = finding(verdict="describes, does not implement", line_range="1-2", reason=HARD)
    spec = [{**checks.design()["test_spec"][0], "description": HARD, "must_catch": [HARD]}]

    code, receipt, _, _ = call(
        deployed, ws, answer(test_spec=spec, file_findings=[hard]), monkeypatch, capsys)

    assert_completed(code, receipt)
    data = yaml.safe_load((ws / "results" / f"{A}.yaml").read_text(encoding="utf-8"))
    assert data["file_findings"] == [{**hard, "decision": None}]
    assert data["test_spec"] == spec


def test_code_sets_the_authorship_mark_and_the_day(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900d-2-v
    # angle: criterion
    ws = real.shop(tmp_path, st.DESIGNER)
    code, receipt, _, _ = call(deployed, ws, answer(), monkeypatch, capsys)
    assert_completed(code, receipt)
    data = yaml.safe_load((ws / "results" / f"{A}.yaml").read_text(encoding="utf-8"))
    assert data["test_design_authorship"] == {
        "step": "test-designer", "date": date.today().isoformat()}


def test_the_call_asks_for_fields_and_not_for_file_texts(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900d-2-v
    # angle: criterion
    ws = real.shop(tmp_path, st.DESIGNER)
    code, receipt, calls, _ = call(deployed, ws, answer(), monkeypatch, capsys)
    assert_completed(code, receipt)
    argv = calls[0]["argv"]
    shape = json.loads(argv[argv.index("--json-schema") + 1])
    assert sorted(shape["properties"]) == ["anomalies", "records"]
    record = shape["properties"]["records"]["items"]
    assert sorted(record["properties"]) == sorted(["id", *OWNED, "reference_file_path"])
    assert record["additionalProperties"] is False
    spec = record["properties"]["test_spec"]["items"]["properties"]
    assert {"description", "must_catch", "proves_clause"} <= set(spec)
    assert "decision" not in record["properties"]["file_findings"]["items"]["properties"]
    frame = " ".join(calls[0]["system"].split("Output schema:")[0].split())
    assert "Never return YAML" in frame
    assert "complete new text" not in frame


@pytest.mark.parametrize("change, word", [
    ({"criteria": "Given x"}, "criteria"),
    ({"file_findings": [finding(decision=None)]}, "decision"),
    ({"file_findings": [finding(verdict="fine")]}, "fine"),
    ({"test_spec": "- name: x"}, "test_spec"),
    ({"id": B}, "twice"),
])
def test_an_answer_of_another_form_is_refused_with_the_place(
    deployed, tmp_path, monkeypatch, capsys, change, word,
):
    # covers: DK-900d-2-v
    # angle: failure
    ws = real.shop(tmp_path, st.DESIGNER)
    code, receipt, _, _ = call(deployed, ws, answer(**change), monkeypatch, capsys)
    assert_refused(code, receipt, 4, word)
    assert published(ws / "results") == []


def test_a_record_with_nothing_written_is_not_taken_for_finished(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-900d-2-v
    # angle: discrimination
    ws = real.shop(tmp_path, st.DESIGNER)
    code, receipt, _, _ = call(
        deployed, ws, answer(**{key: [] for key in OWNED}), monkeypatch, capsys)
    assert_refused(code, receipt, 4, f"{A}: test_spec")


def test_a_decided_finding_stays_decided(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900d-2-v
    # angle: discrimination
    ws = real.shop(tmp_path, st.DESIGNER)
    decided = finding(verdict="describes, does not implement", line_range="1-2",
                      decision={"choice": "assignment stands", "reason": "Fine.", "by": "it-po"})
    st.write_record(ws, {**st.stored(ws, A), "file_findings": [decided],
                         "file_findings_opened_files": [CODE]})
    st._put_pre_pass(ws)
    again = finding(verdict="describes, does not implement", line_range="1-3", reason="Again.")

    code, receipt, _, _ = call(deployed, ws, answer(file_findings=[again]), monkeypatch, capsys)

    assert_completed(code, receipt)
    data = yaml.safe_load((ws / "results" / f"{A}.yaml").read_text(encoding="utf-8"))
    assert data["file_findings"] == [decided]
