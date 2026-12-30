"""DK-900d-2-iv: an author whose record is no readable YAML is told the place and the problem."""

from __future__ import annotations

import re

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import assert_refused

#: One record of the valid answer of each role that writes YAML itself.
RECORD = {st.OWNER: "PLT-200.yaml", st.ITPO: f"{st.L2_IDS[0]}.yaml"}
#: The unquoted clause that stopped gr-plan-15436938: a colon far into a long line.
LONG = "FAR-AWAY " + "the other records are still checked and " * 11 + "the level is named: L9"


@pytest.mark.parametrize("role", checks.yaml_roles())
@pytest.mark.parametrize("line, problem, near", [
    (f"notes: {LONG}", "mapping values are not allowed here", "level is named: L9"),
    ("notes: \"never closed", "found unexpected end of stream", ""),
    ("notes: {verdict: a, b", "expected ',' or '}'", ""),
], ids=["colon", "open-quote", "open-brace"])
def test_unreadable_yaml_is_refused_with_line_column_and_problem(
    deployed, tmp_path, monkeypatch, capsys, role, line, problem, near,
):
    # covers: DK-900d-2-iv
    # angle: discrimination
    ws = real.shop(tmp_path, role)
    files = checks.good_files(ws, role)
    name = RECORD[role]
    files[name] += f"{line}\n"

    code, receipt, _, err = real.shop_call(deployed, ws, role, files, monkeypatch, capsys)

    assert_refused(code, receipt, 4, f"{name} is not readable YAML")
    said = receipt["error"]
    place = re.search(r"line (\d+), column (\d+)", said)
    assert place and problem in said and near in said, said
    if near:
        number, column = files[name].split("\n").index(line) + 1, line.index(": L9") + 1
        assert (int(place[1]), int(place[2])) == (number, column)
    shown = re.search(r"near '(.*)'\. Quote", said)
    assert shown and len(shown[1]) <= 60, said
    assert "FAR-AWAY" not in said + err and "criteria" not in said, "the record is repeated"
    assert len(said) < 400


@pytest.mark.parametrize("role", checks.yaml_roles())
@pytest.mark.parametrize("line, after, column, problem", [
    ("notes: a\x07b", "", 9, "special characters are not allowed"),
    ("notes: 2026-02-31", "", 8, "this is no valid timestamp"),
    ("notes: !important now", "", 8, "'!important'"),
    ("notes: *star", "", 8, "aliases are not accepted"),
    ("notes: \"never closed", "z1: 1\nz2: 2\n", 8, "found unexpected end of stream"),
    ("notes: [never closed", "\n\n", 8, "expected ',' or ']'"),
], ids=["control-character", "date", "tag", "alias", "open-quote", "open-bracket"])
def test_the_place_is_where_the_author_has_to_repair(
    deployed, tmp_path, monkeypatch, capsys, role, line, after, column, problem,
):
    # covers: DK-900d-2-iv
    # angle: discrimination
    ws = real.shop(tmp_path, role)
    files = checks.good_files(ws, role)
    name = RECORD[role]
    number = files[name].count("\n") + 1
    files[name] += f"{line}\n{after}"

    code, receipt, _, _ = real.shop_call(deployed, ws, role, files, monkeypatch, capsys)

    assert_refused(code, receipt, 4, f"at line {number}, column {column}")
    assert problem in receipt["error"]
