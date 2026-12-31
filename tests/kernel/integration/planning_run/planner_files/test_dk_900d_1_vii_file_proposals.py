"""DK-900d-1-vii: the technical planner is sent the files the file search proposes.

The first tests drive a planning run as in production, the planner over a stubbed ``claude``. The
size is checked on a small repository of its own. No model is called.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.gives_back.test_dk_900d_2_vi_planner_fields import (
    _to_the_planner,
)

pytestmark = pytest.mark.shared_layout_reader

HEADING = "## file_proposals\n"
SAYS = "GOAL: Tell a shopper about a sold out plant."


def _proposals(goal: str) -> str:
    """The section of the planner's starting context that names files; '' without one."""
    return goal.partition(HEADING)[2].partition("\n## ")[0]


def _module() -> Any:
    from kernel.graphs.planning.evidence import file_proposals

    return file_proposals


def _repository(base: Path, files: dict[str, str], records: list[str]) -> Path:
    """A git repository with these files and one requirement per id, all committed."""
    root = base / "repository"
    for ac_id in records:
        files = {**files, f"{sup.AC_STORE}/shop/{ac_id}.yaml": yaml.safe_dump({
            "id": ac_id, "title": "The greenhouse sensor reports its humidity", "level": "L2",
            "criteria": "Then the greenhouse sensor reports its humidity"})}
    for name, text in files.items():
        sup._put(root / name, text)
    sup.git(root, "init", "-q", "-b", "work")
    sup.git(root, "add", "-A")
    sup.git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c",
            "core.hooksPath=no-hooks", "commit", "-q", "-m", "all")
    return root


def _sensors(count: int) -> dict[str, str]:
    """Files about the subject of the requirements, among as many that are not."""
    return {f"shop/{kind}_{number:03}.py": f'"""GOAL: {text} {number}."""\n'
            for number in range(count)
            for kind, text in (("sensor", "Greenhouse sensor with humidity"), ("other", "Keep"),
                               ("more", "Something"))}


def test_the_planner_is_sent_the_files_found_for_each_record(project, monkeypatch):
    # covers: DK-900d-1-vii
    # angle: reachability
    source = project.workspace / _answers.SOURCE_FILE
    sup._put(source, f'"""{SAYS}"""\n' + source.read_text(encoding="utf-8"))
    sup.git(project.workspace, "commit", "-q", "-am", "say what the module is for")

    outcome, calls = _to_the_planner(project, monkeypatch)

    assert outcome.status == "waiting_human", project.record().failure
    sent = _proposals(calls[0]["goal"])
    for record in calls[0]["records"]:
        assert f"### {record['id']}\n" in sent, sent
    lines = [line for line in sent.splitlines() if line.startswith(f"- {_answers.SOURCE_FILE} | ")]
    assert lines and "words of the requirement" in lines[0], sent
    assert "Tell a shopper about a sold out plant." in lines[0]
    assert "unit_tests/shop/test_existing.py" not in sent, "a test is never proposed"


def test_the_planner_is_told_what_the_proposals_are(project, monkeypatch):
    # covers: DK-900d-1-vii
    # angle: criterion
    _, calls = _to_the_planner(project, monkeypatch)

    system = " ".join(calls[0]["system"].split("Output schema:")[0].split())
    for words in ('"## file_proposals" section', "evidence and no order",
                  'Declare a path as "existing" only when this evidence names it',
                  'a file the change creates as "to_be_created"'):
        assert words in system, words


def test_a_search_that_fails_is_said_and_the_run_goes_on(project, monkeypatch):
    # covers: DK-900d-1-vii
    # angle: failure
    from kernel.graphs.build_run.file_choice.git_read import GitReadError

    def broken(*_: Any, **__: Any) -> Any:
        raise GitReadError("SEARCH-IS-BROKEN")

    monkeypatch.setattr(_module(), "load_snapshot", broken)

    outcome, calls = _to_the_planner(project, monkeypatch)

    assert (outcome.status, outcome.gate.stage) == ("waiting_human", "itpo")
    assert "SEARCH-IS-BROKEN" in _proposals(calls[0]["goal"])


def test_the_proposals_keep_their_size_and_say_what_is_left_out(tmp_path):
    # covers: DK-900d-1-vii
    # angle: boundary
    ids = [f"SHO-100a-{number}" for number in range(1, 13)]
    root = _repository(tmp_path, _sensors(60), ids)

    text = _module().proposals(root, ids)

    assert len(text.encode("utf-8")) <= _module().MOST_BYTES
    parts = text.split("### ")[1:]
    assert [part.splitlines()[0] for part in parts] == ids
    for part in parts:
        named = [line for line in part.splitlines() if line.startswith("- shop/")]
        assert named, part
        assert f"({40 - len(named)} more were found and are left out for their size)" in part


def test_one_record_gets_every_file_the_search_proposes(tmp_path):
    # covers: DK-900d-1-vii
    # angle: discrimination
    from kernel.graphs.build_run.file_choice import search

    best = {"zz/greenhouse_sensor_reports_humidity.py": "# reports its humidity\n"}
    root = _repository(tmp_path, {**_sensors(60), **best}, ["SHO-100a-1"])

    text = _module().proposals(root, ["SHO-100a-1"])

    wanted = [entry["path"] for entry in search.propose(root, "SHO-100a-1")]
    named = [line[2:].split(" | ")[0] for line in text.splitlines() if line.startswith("- ")]
    assert len(wanted) == 40 and named == wanted, "best first, as the search ranks them"
    assert named != sorted(named), "the order of the paths would show nothing here"
    assert "left out" not in text


def test_a_record_that_is_not_stored_is_named_and_the_others_are_searched(tmp_path):
    # covers: DK-900d-1-vii
    # angle: failure
    root = _repository(tmp_path, _sensors(3), ["SHO-100a-1"])

    text = _module().proposals(root, ["SHO-100a-9", "SHO-100a-1"])

    missing, found = text.split("### ")[1:]
    assert "nothing was searched" in missing and "SHO-100a-9" in missing
    assert "- shop/sensor_000.py | " in found
