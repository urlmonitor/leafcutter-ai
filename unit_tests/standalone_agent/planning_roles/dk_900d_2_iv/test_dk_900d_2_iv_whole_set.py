"""DK-900d-2-iv: what a role that hands records back is told about the whole set of them."""

from __future__ import annotations

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import assert_refused

A, B = st.L2_IDS
EXTRA = f"{A}-i"
ROLES = (st.ITPO, st.DESIGNER)


def _refusal(deployed, base, role, change, monkeypatch, capsys) -> str:
    """The refusal of an answer whose set of records ``change`` edits."""
    ws = real.shop(base, role)
    files = checks.good_files(ws, role)
    change(files)
    code, receipt, _, _ = real.shop_call(deployed, ws, role, files, monkeypatch, capsys)
    assert_refused(code, receipt, 4)
    assert not (ws / "results").exists() or not list((ws / "results").iterdir())
    return receipt["error"]


def _split(files) -> None:
    files[f"{EXTRA}.yaml"] = files[f"{A}.yaml"].replace(f"id: {A}", f"id: {EXTRA}")


@pytest.mark.parametrize("role", ROLES)
def test_a_missing_record_is_named_as_missing_and_the_whole_set_is_wanted(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-900d-2-iv
    # angle: discrimination
    said = _refusal(deployed, tmp_path, role, lambda f: f.pop(f"{B}.yaml"), monkeypatch, capsys)
    missing, _, again = said.partition("Return the complete set again")
    assert f"Missing: {B}" in missing and A not in missing
    assert A in again and B in again and "unchanged" in again
    assert "Extra" not in said and "splitting" not in said


@pytest.mark.parametrize("role", ROLES)
def test_an_extra_record_is_named_as_extra_with_the_word_on_splitting(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-900d-2-iv
    # angle: discrimination
    said = _refusal(deployed, tmp_path, role, _split, monkeypatch, capsys)
    named, _, again = said.partition("Return the complete set again")
    assert f"Extra: {EXTRA}" in named and "splitting a record is not supported" in named
    assert "Missing" not in said
    assert EXTRA not in again and A in again and B in again


def test_missing_and_extra_records_are_named_apart(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900d-2-iv
    # angle: criterion
    def both(files) -> None:
        _split(files)
        del files[f"{B}.yaml"]

    said = _refusal(deployed, tmp_path, st.ITPO, both, monkeypatch, capsys)
    assert f"Missing: {B}." in said and f"Extra: {EXTRA};" in said


@pytest.mark.parametrize("role", ROLES)
def test_the_first_call_already_asks_for_records_left_unchanged(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-900d-2-iv
    # angle: criterion
    ws = real.shop(tmp_path, role)
    code, receipt, calls, _ = real.shop_call(
        deployed, ws, role, checks.good_files(ws, role), monkeypatch, capsys)
    assert code == 0, receipt
    frame = " ".join(calls[0]["system"].split("Output schema:")[0].split())
    assert "every handed record" in frame
    assert "an answer that leaves one out is refused" in frame
