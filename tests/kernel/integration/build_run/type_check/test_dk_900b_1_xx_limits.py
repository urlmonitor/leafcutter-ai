"""DK-900b-1-xx: the end of the returns, and a type check that is missing or gives no verdict."""

# criterion: DK-900b-1-xx
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.type_check import _typed as ty

pytestmark = pytest.mark.shared_layout_reader

REFUSES = "the type check of the pull request refuses "


def test_a_second_type_error_in_the_code_asks_a_person_and_names_it(install, tmp_path):
    # covers: DK-900b-1-xx
    # angle: boundary
    project = ty.made(install, tmp_path)

    outcome = ty.run(project, codes=[ty.TYPED_CODE])

    assert (outcome.status, outcome.gate.stage) == ("waiting_human", "green_gate")
    assert ty.roles(project) == ["test-writer", "python-coder", "python-coder"]
    assert REFUSES + ty.CODE_FINDING in ty.question(project, outcome)
    assert project.step_calls("commit") == []


def test_after_three_returns_a_person_is_asked_and_can_send_the_tests_back(install, tmp_path):
    # covers: DK-900b-1-xx
    # angle: boundary
    project = ty.made(install, tmp_path)

    outcome = ty.run(project, tests=[ty.TYPED_TEST])

    assert (outcome.status, outcome.gate.stage) == ("waiting_human", "green_gate")
    assert ty.roles(project) == [*ty.FOUR[:2], *["test-writer"] * 3]
    assert REFUSES + ty.TEST_FINDING in ty.question(project, outcome)

    done = ty.choose(project, "redraft", [ty.GOOD], [ty.CODE])

    assert done.status == "waiting_host", project.record().failure
    assert ty.roles(project)[5:] == ["test-writer", *ty.FOUR[2:]], "the coder did nothing wrong"
    assert ty.sent(ty.TEST_FINDING) in ty.told(project, "test-writer")[-1]


def test_a_project_without_the_check_goes_on_and_says_so(install, tmp_path, caplog):
    # covers: DK-900b-1-xx
    # angle: criterion
    project = ty.made(install, tmp_path, check=False)

    with caplog.at_level(logging.WARNING):
        outcome = ty.run(project, codes=[ty.TYPED_CODE])

    assert outcome.status == "waiting_host", project.record().failure
    assert ty.roles(project) == ty.FOUR
    why = "this project has no scripts/ci/mypy_ratchet.py"
    assert ty.greens(project)[0]["types_not_checked"] == why
    assert f"Types were not checked: {why}." in ty.pull_request(project)
    assert f"types are not checked: {why}" in caplog.text


def _start_without_mypy(project: sup.Project) -> Any:
    """Start the run with a Python whose steps find no mypy."""
    # The stand-in for GitHub already takes the one file every Python process reads first.
    first = Path(os.environ["PYTHONPATH"].split(os.pathsep)[0]) / "sitecustomize.py"
    with first.open("a", encoding="utf-8") as text:
        text.write("import sys\nsys.modules['mypy'] = None\n")
    return sup.start(project)


def test_a_python_without_mypy_goes_on_and_says_so(install, tmp_path):
    # covers: DK-900b-1-xx
    # angle: failure
    project = ty.made(install, tmp_path)

    outcome = ty.drive(project, [ty.GOOD], [ty.TYPED_CODE], lambda: _start_without_mypy(project))

    assert outcome.status == "waiting_host", project.record().failure
    assert "Types were not checked: mypy is not installed" in ty.pull_request(project)


def test_a_check_without_a_verdict_stops_the_run_before_the_review(install, tmp_path):
    # covers: DK-900b-1-xx
    # angle: failure
    project = ty.made(install, tmp_path, {"mypy.ini": "[mypy]\nplugins = no_such_plugin\n"})

    outcome = ty.run(project)

    assert outcome.status == "failed"
    failure: Any = project.record().failure
    assert (failure.node, failure.code) == ("green_gate", "types_not_checked")
    assert failure.restartable is True
    assert "no_such_plugin" in failure.remedy
    assert ty.roles(project) == ty.FOUR[:2]


def test_an_install_without_the_script_starts_no_run(install, tmp_path):
    # covers: DK-900b-1-xx
    # angle: seam
    script = install / "scripts" / "build_orchestration" / "type_check.py"
    aside = script.rename(script.with_suffix(".aside"))
    try:
        project = ty.made(install, tmp_path)
        outcome = ty.run(project)
    finally:
        aside.rename(script)

    assert outcome.status == "failed"
    failure: Any = project.record().failure
    assert failure.code == "install_incomplete"
    assert "type_check.py" in failure.remedy


def test_files_that_are_no_python_need_no_check(tmp_path):
    # covers: DK-900b-1-xx
    # angle: discrimination
    """No script is called: this install has none."""
    from kernel.graphs.workspace_steps import gates

    env: Any = type("Env", (), {"install_root": tmp_path, "run_id": "r"})()
    state = {"workspace": str(tmp_path)}

    assert gates.types(env, state, "green_gate", ["web/page.ts", "docs/a.md"]) == {}
