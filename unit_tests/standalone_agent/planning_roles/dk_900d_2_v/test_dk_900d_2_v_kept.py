"""DK-900d-2-v: what code keeps of a record: decisions, the rest of a field, every character."""

from __future__ import annotations

import logging

import pytest
import yaml

from kernel.standalone_agent.errors import OutputRejectedError
from kernel.standalone_agent.families.planning.design_fields import record_text
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import assert_completed
from unit_tests.standalone_agent.planning_roles.dk_900d_2_v.test_dk_900d_2_v_owned_fields import (
    A, CODE, answer, call, finding, put_raw,
)

STANDS = {"choice": "assignment stands", "reason": "Fine.", "by": "it-po"}
DESCRIBES = finding(verdict="describes, does not implement", line_range="1-2", decision=STANDS)
ELSEWHERE = finding(verdict="behaviour found elsewhere", found_in="src/shop/old.py",
                    decision=dict(STANDS))
NEEDS = """it_requirements:
  # why: a person wrote this
  config_schema_fragment: {type: string}
  n_location_rule:   '1'
  required_skills: [python-coder]
  post_write_commands: []
"""
PRICE = "src/shop/price.py"
FILLED = f"  reference_file_path: {PRICE}\n"


def _result(ws) -> str:
    return (ws / "results" / f"{A}.yaml").read_bytes().decode("utf-8")


def _bare(entry: dict) -> dict:
    return {key: value for key, value in entry.items() if key != "decision"}


@pytest.mark.parametrize("given, more", [
    ([finding()], []), ([], []), ([_bare(DESCRIBES)], []),
    ([_bare(ELSEWHERE), _bare(DESCRIBES)], []),
    ([finding(verdict="behaviour found elsewhere", found_in=CODE)],
     [finding(verdict="behaviour found elsewhere", found_in=CODE, decision=None)]),
], ids=["contradicted", "all-left-out", "one-left-out", "both-again", "a-new-one"])
def test_every_decided_finding_stays_and_a_difference_is_logged(
    deployed, tmp_path, monkeypatch, capsys, caplog, given, more,
):
    # covers: DK-900d-2-v
    # angle: discrimination
    ws = real.shop(tmp_path, st.DESIGNER)
    st.write_record(ws, {**st.stored(ws, A), "file_findings": [DESCRIBES, ELSEWHERE],
                         "file_findings_opened_files": [CODE]})
    st._put_pre_pass(ws)
    reply = answer(file_findings=given, file_findings_opened_files=[CODE] if given else [])

    code, receipt, _, _ = call(deployed, ws, reply, monkeypatch, capsys)

    assert_completed(code, receipt)
    data = yaml.safe_load(_result(ws))
    assert data["file_findings"] == [DESCRIBES, ELSEWHERE, *more]
    assert data["file_findings_opened_files"] == [CODE], "the decided finding needs its file"
    assert ("decided finding" in caplog.text) == (len(given) != 2)


@pytest.mark.parametrize("ending", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("hold, stays", [("reference file pending", False), ("ask legal", True)])
def test_filling_the_reference_file_changes_that_value_alone(
    deployed, tmp_path, monkeypatch, capsys, ending, hold, stays,
):
    # covers: DK-900d-2-v
    # angle: real_artifact
    ws = real.shop(tmp_path, st.DESIGNER)
    st.put(ws / PRICE, "def price():\n    return 1\n")
    record = {k: v for k, v in st.stored(ws, A).items() if k != "it_requirements"}
    mark = f"hold_reason: {hold}\n"
    text = yaml.safe_dump(record, sort_keys=False) + NEEDS + mark
    put_raw(ws, text.replace("\n", ending).encode("utf-8"))

    code, receipt, _, _ = call(
        deployed, ws, answer(reference_file_path=PRICE), monkeypatch, capsys)

    if stays:  # only a record that awaits its reference file may get one
        assert code == 4 and "it_requirements" in receipt["error"], receipt
        assert "hold_reason" not in receipt["error"], "another person's marker was cleared"
        return
    assert_completed(code, receipt)
    assert (NEEDS + FILLED).replace("\n", ending) in _result(ws)
    assert "hold_reason" not in _result(ws)


@pytest.mark.parametrize("held, wanted", [
    ("  a: 1\n  reference_file_path: null  # to be found\n  b:   2\n",
     "  a: 1\n  reference_file_path: x/y.py  # to be found\n  b:   2\n"),
    ("  reference_file_path:\n  a: 1\n", "  reference_file_path: x/y.py\n  a: 1\n"),
    ("  a: |\n    text\n\n", "  a: |\n    text\n  reference_file_path: x/y.py\n\n"),
], ids=["replaced", "empty", "after-a-text"])
def test_an_inner_value_is_set_where_it_stands(held, wanted):
    # covers: DK-900d-2-v
    # angle: criterion
    text = f"id: A\nneeds:\n{held}# a remark\nz:   1\n"
    after = record_text.written(
        text, yaml.safe_load(text), {}, inner=("needs", "reference_file_path", "x/y.py"))
    assert after == f"id: A\nneeds:\n{wanted}# a remark\nz:   1\n"


@pytest.mark.parametrize("field", [
    "needs: {a: 1}\n", "needs: {}\n", "needs:\n  reference_file_path: >-\n    old\n",
    "needs: {a: 1,}\n", "needs:\n  a: &x old\n  reference_file_path: *x\n"])
def test_an_inner_value_of_another_layout_is_read_back_as_given(field):
    # covers: DK-900d-2-v
    # angle: boundary
    text = f"id: A # kept\n{field}z:   1\n"
    before = yaml.safe_load(text)
    after = record_text.written(
        text, before, {}, inner=("needs", "reference_file_path", "x, y: #1.py"))
    assert yaml.safe_load(after)["needs"] == {
        **before["needs"], "reference_file_path": "x, y: #1.py"}
    assert after.startswith("id: A # kept\n") and after.endswith("\nz:   1\n")


def test_a_name_used_outside_the_replaced_field_does_not_break_the_writer():
    # covers: DK-900d-2-v
    # angle: failure
    """Without the field the name stands for nothing, so the record is written anew."""
    text = "id: A\nneeds: &n {reference_file_path: null}\nz: *n\n"
    before = yaml.safe_load(text)
    after = record_text.written(text, before, {}, inner=("needs", "reference_file_path", "x.py"))
    assert yaml.safe_load(after) == {**before, "needs": {"reference_file_path": "x.py"}}


@pytest.mark.parametrize("text", ["id: A\nz: 1\n", "{id: A, z: 1}\n"], ids=["in-place", "anew"])
def test_the_line_break_that_yaml_loses_arrives(text):
    # covers: DK-900d-2-v
    # angle: discrimination
    said = "first\x85second\u2028größer"
    after = record_text.written(text, {"id": "A", "z": 1}, {"reason": said})
    assert yaml.safe_load(after) == {"id": "A", "z": 1, "reason": said}


def test_a_field_that_cannot_be_read_back_is_refused_by_name(caplog):
    # covers: DK-900d-2-v
    # angle: failure
    """A number that equals nothing stands for any value the written text would not return."""
    with caplog.at_level(logging.WARNING), pytest.raises(OutputRejectedError) as refused:
        record_text.written("id: A\nz: 1\n", {"id": "A", "z": 1}, {"reason": float("nan")})
    assert "A: these fields cannot be stored as they are: reason" in str(refused.value)
    assert refused.value.content_findings


def test_an_edit_that_would_say_something_else_is_not_used():
    # covers: DK-900d-2-v
    # angle: failure
    """The text says another thing than the caller read: only reading it back notices."""
    text = "id: A\nz: 1\nnew: 0\n"
    after = record_text.written(text, {"id": "A", "z": 2}, {"new": 1})
    assert yaml.safe_load(after) == {"id": "A", "z": 2, "new": 1}


def test_what_the_designer_noted_reaches_the_person(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900d-2-v
    # angle: criterion
    ws = real.shop(tmp_path, st.DESIGNER)
    code, receipt, _, err = call(deployed, ws, answer(), monkeypatch, capsys)
    assert_completed(code, receipt)
    assert "anomaly: noted" in err
