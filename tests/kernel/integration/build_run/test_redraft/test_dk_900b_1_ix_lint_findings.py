"""DK-900b-1-ix: a lint finding in a drafted file goes back to its author."""

# criterion: DK-900b-1-ix
from __future__ import annotations

from typing import Any

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.producers import _web_support as web
from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_v_three_returns import (
    CODE,
    GOOD,
    _drafts,
    _roles,
    _run,
)

pytestmark = pytest.mark.shared_layout_reader

SOURCE = _answers.SOURCE_PATH
TEST = _answers.TEST_PATH
UNCLEAN = GOOD.replace("import importlib.util\n", "import importlib.util\nimport os\n")
UNCLEAN_CODE = "import os\n" + CODE
TEST_FINDING = TEST + ":4:8: F401 `os`"
CODE_FINDING = SOURCE + ":1:8: F401 `os`"


def _start(install, base, patch, files, tests, codes):
    """A project with extra committed files, the scripted drafts and a started run."""
    patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    project = sup.make_project(install, base)
    if files:
        for name, text in files.items():
            sup._put(project.workspace / name, text)
        sup.git(project.workspace, "add", "-A")
        sup.git(project.workspace, "commit", "-q", "-m", "project files")
        sup.git(project.workspace, "update-ref", "refs/remotes/origin/main", "HEAD")
    sup.scenario(project, patch)
    _drafts(patch, tests, codes)
    return project, sup.start(project)


def test_a_finding_in_the_tests_goes_to_the_test_writer_before_any_code(
        install, tmp_path_factory):
    # covers: DK-900b-1-ix
    # angle: reachability
    assert UNCLEAN != GOOD
    project, outcome = _run("ix-tests", install, tmp_path_factory, [UNCLEAN, GOOD])

    assert outcome.status == "waiting_host", project.record().failure
    assert _roles(project) == ["test-writer", "test-writer", "python-coder", "pr-reviewer",
                               "test-breaker"]
    assert TEST_FINDING in project.calls[1]["goal"]
    assert "AssertionError" not in project.calls[1]["goal"]


def test_a_finding_in_the_code_goes_to_the_coder_with_the_failed_tests(
        install, tmp_path_factory):
    # covers: DK-900b-1-ix
    # angle: criterion
    gone = UNCLEAN_CODE.replace('"out-of-stock"', '"gone"')
    assert gone != UNCLEAN_CODE
    project, outcome = _run("ix-code", install, tmp_path_factory, [GOOD],
                            [{SOURCE: gone}, {SOURCE: CODE}])

    assert outcome.status == "waiting_host", project.record().failure
    assert _roles(project) == ["test-writer", "python-coder", "python-coder", "pr-reviewer",
                               "test-breaker"]
    goal = project.calls[2]["goal"]
    assert CODE_FINDING in goal
    assert "'gone' == 'out-of-stock'" in goal


@pytest.mark.parametrize("which", ["tests", "code"])
def test_a_second_unclean_draft_asks_a_person_and_names_the_finding(
        which, install, tmp_path_factory):
    # covers: DK-900b-1-ix
    # angle: boundary
    if which == "tests":
        project, outcome = _run("ix-asks-tests", install, tmp_path_factory, [UNCLEAN])
        stage, roles, finding = "red_gate", ["test-writer", "test-writer"], TEST_FINDING
    else:
        project, outcome = _run("ix-asks-code", install, tmp_path_factory, [GOOD],
                                [{SOURCE: UNCLEAN_CODE}])
        stage, finding = "green_gate", CODE_FINDING
        roles = ["test-writer", "python-coder", "python-coder"]

    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.stage == stage
    assert _roles(project) == roles
    question = project.store().load_interaction(
        sup.RUN_ID, outcome.gate.interaction_id).question
    assert "the lint check of the commit refuses " + finding in question


def test_the_rules_are_those_of_the_project(install, tmp_path, monkeypatch):
    # covers: DK-900b-1-ix
    # angle: discrimination
    files = {"ruff.toml": '[lint]\nselect = ["E741"]\n'}
    project, outcome = _start(install, tmp_path, monkeypatch, files,
                              [UNCLEAN + "\n\nl = 1\n", UNCLEAN], [{SOURCE: UNCLEAN_CODE}])

    assert outcome.status == "waiting_host", project.record().failure
    assert _roles(project) == ["test-writer", "test-writer", "python-coder", "pr-reviewer",
                               "test-breaker"]
    goal = project.calls[1]["goal"]
    assert "E741" in goal
    assert "F401" not in goal


def test_a_check_without_a_verdict_stops_the_run_before_any_code(
        install, tmp_path, monkeypatch):
    # covers: DK-900b-1-ix
    # angle: failure
    project, outcome = _start(install, tmp_path, monkeypatch,
                              {"leafcutter-lint.json": "{"}, [GOOD], None)

    assert outcome.status == "failed"
    failure: Any = project.record().failure
    assert failure.node == "red_gate"
    assert failure.code == "lint_not_checked"
    assert failure.restartable is True
    assert "leafcutter-lint.json" in failure.remedy
    assert _roles(project) == ["test-writer"]


def test_an_install_without_the_check_starts_no_run(install, tmp_path, monkeypatch):
    # covers: DK-900b-1-ix
    # angle: seam
    check = install / "scripts" / "commit_guardian" / "check_lint_gate.py"
    aside = check.rename(check.with_suffix(".aside"))
    try:
        project, outcome = _start(install, tmp_path, monkeypatch, {}, [GOOD], None)
    finally:
        aside.rename(check)

    assert outcome.status == "failed"
    failure: Any = project.record().failure
    assert failure.node == "start"
    assert failure.code == "install_incomplete"
    assert "check_lint_gate.py" in failure.remedy
    assert project.calls == []


def test_drafted_web_files_are_not_read_as_python(install, tmp_path, monkeypatch):
    # covers: DK-900b-1-ix
    # angle: discrimination
    project = web.make_web_project(install, tmp_path, monkeypatch)
    web.answer_with(project, monkeypatch)
    outcome = sup.start(project)

    assert outcome.status == "waiting_host", project.record().failure
    assert _roles(project) == ["test-writer", "frontend-coder", "pr-reviewer", "test-breaker"]
