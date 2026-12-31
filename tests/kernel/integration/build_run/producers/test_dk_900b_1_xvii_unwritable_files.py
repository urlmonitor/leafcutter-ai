"""DK-900b-1-xvii: a build run does not start for files that none of its authors may write."""

from __future__ import annotations

from typing import Any

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run.producers import _web_support as web
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.producers.test_dk_900b_1_x_folder_limit import (
    _declared, _refused, _start,
)

# criterion: DK-900b-1-xvii
pytestmark = pytest.mark.shared_layout_reader

CODE = (_answers.SOURCE_PATH, "existing")
NEW = "to_be_created"


def _design(**changes: Any) -> list[dict[str, Any]]:
    recorded: Any = _answers.RECORD["test_spec"]
    return [{**item, **changes} for item in recorded]


@pytest.mark.parametrize(("changes", "path", "way_out"), [
    pytest.param(
        {"declared_files": _declared(CODE, ("scripts/badge_tests/__init__.py", NEW))},
        "scripts/badge_tests/__init__.py", "choose a folder whose name does not mark it",
        id="code-in-a-folder-named-like-tests"),
    pytest.param(
        {"declared_files": _declared(CODE, ("unit_tests/_helper.py", NEW))},
        "unit_tests/_helper.py", "put its content into the test file", id="declared-helper"),
    pytest.param(
        {"test_spec": _design(description="New file test_x.py, beside it a conftest.py.")},
        "unit_tests/conftest.py", "put its content into the test file", id="designed-conftest"),
    pytest.param(
        {"test_spec": _design(target_dir="scripts/")},
        "scripts/", "name a folder below tests/", id="designed-folder"),
])
def test_a_start_for_a_file_no_author_may_write_is_refused(
        install, tmp_path, monkeypatch, changes, path, way_out):
    # covers: DK-900b-1-xvii
    # angle: reachability
    project, outcome = _start(install, tmp_path, monkeypatch, {"notes.txt": "x\n"}, changes)

    remedy = _refused(project, outcome, "files_not_writable")

    assert _answers.AC_ID in remedy
    assert path in remedy
    assert way_out in remedy


def _buildable() -> list[Any]:
    helper = "unit_tests/_helper.py"
    return [
        pytest.param({}, {"declared_files": _declared(
            CODE, ("scripts/badge.py", NEW), (_answers.TEST_PATH, NEW))}, id="new-code-and-test"),
        pytest.param({helper: "x = 1\n"}, {"declared_files": _declared(CODE, (helper, "existing"))},
                     id="helper-that-exists"),
        pytest.param({"unit_tests/conftest.py": "\n"},
                     {"test_spec": _design(description="New test_x.py, beside it a conftest.py.")},
                     id="conftest-added-before"),
    ]


@pytest.mark.parametrize(("files", "changes"), _buildable())
def test_a_requirement_the_authors_can_build_starts(
        install, tmp_path, monkeypatch, files, changes):
    # covers: DK-900b-1-xvii
    # angle: discrimination
    project, outcome = _start(
        install, tmp_path, monkeypatch, {"notes.txt": "x\n", **files}, changes)

    failure = project.record().failure
    assert outcome.status == "waiting_host", failure


def test_a_web_helper_in_the_test_folder_is_refused(install, tmp_path, monkeypatch):
    # covers: DK-900b-1-xvii
    # angle: boundary
    project = web.make_web_project(install, tmp_path, monkeypatch, changes={
        "declared_files": _declared((web.SOURCE, "existing"), ("web/__tests__/helper.ts", NEW))})
    web.answer_with(project, monkeypatch)

    outcome = sup.start(project)

    assert "web/__tests__/helper.ts" in _refused(project, outcome, "files_not_writable")
