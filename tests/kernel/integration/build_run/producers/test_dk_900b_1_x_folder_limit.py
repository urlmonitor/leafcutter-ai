"""DK-900b-1-x: a build run does not start when a folder would hold more files than the commit allows."""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
from typing import Any

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

# criterion: DK-900b-1-x
pytestmark = pytest.mark.shared_layout_reader

GUARD = ("scripts", "commit_guardian")


def _fill(folder: str, number: int) -> dict[str, str]:
    """number - 1 small files, so that the folder (which holds one file) holds number."""
    return {f"{folder}/filler_{index}.py": "x = 1\n" for index in range(number - 1)}


def _start(install: Path, base: Path, patch: Any, files: dict[str, str],
           changes: dict[str, Any] | None = None) -> tuple[sup.Project, Any]:
    patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    project = sup.make_project(install, base, changes=changes)
    for name, text in files.items():
        sup._put(project.workspace / name, text)
    sup.git(project.workspace, "add", "-A")
    sup.git(project.workspace, "commit", "-q", "-m", "filled")
    sup.git(project.workspace, "update-ref", "refs/remotes/origin/main", "HEAD")
    sup.scenario(project, patch)
    return project, sup.start(project)


def _refused(project: sup.Project, outcome: Any, code: str) -> str:
    assert outcome.status == "failed"
    failure = project.record().failure
    assert failure.node == "start"
    assert failure.code == code
    assert project.calls == []
    assert sup.git(project.workspace, "status", "--porcelain").strip() == ""
    return failure.remedy


@contextmanager
def _other(path: Path, text: str | None):
    old = path.read_bytes()
    try:
        if text is None:
            path.unlink()
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
        yield
    finally:
        path.write_bytes(old)


def _declared(*items: tuple[str, str]) -> list[dict[str, str]]:
    return [{"path": path, "state": state} for path, state in items]


EXISTING_TEST = "unit_tests/test_existing.py"


def _overfill_cases() -> list[Any]:
    recorded: Any = _answers.RECORD["test_spec"]
    design: list[Any] = [dict(item) for item in recorded]
    for item in design:
        item["description"] = "New file " + _answers.TEST_PATH + ". Like " + EXISTING_TEST
    return [
        pytest.param("scripts", {"declared_files": _declared(
            (_answers.SOURCE_PATH, "existing"), ("scripts/y.py", "to_be_created"))}, id="scripts"),
        pytest.param("unit_tests", {"declared_files": _declared(
            (_answers.SOURCE_PATH, "existing"), (EXISTING_TEST, "existing")),
            "test_spec": design}, id="unit_tests"),
    ]


@pytest.mark.parametrize(("folder", "changes"), _overfill_cases())
def test_a_start_that_would_overfill_a_folder_is_refused(
        install, tmp_path, monkeypatch, folder, changes):
    # covers: DK-900b-1-x
    # angle: reachability
    project, outcome = _start(install, tmp_path, monkeypatch, _fill(folder, 15), changes)

    remedy = _refused(project, outcome, "folder_full")

    assert f"{folder}/ would hold 16 files (limit 15)" in remedy
    assert "Name another folder" in remedy


def _open_name_cases() -> list[Any]:
    recorded: Any = _answers.RECORD["test_spec"]
    beside_the_code = [{**item, "target_dir": "scripts/"} for item in recorded]
    return [
        pytest.param("unit_tests", None, id="test-folder"),
        # The declared code file lies in the designed folder and is no test: one is still to come.
        pytest.param("scripts", {"test_spec": beside_the_code}, id="beside-the-code"),
    ]


@pytest.mark.parametrize(("folder", "changes"), _open_name_cases())
def test_a_test_folder_without_a_file_name_counts_one_new_file(
        install, tmp_path, monkeypatch, folder, changes):
    # covers: DK-900b-1-x
    # angle: criterion
    project, outcome = _start(install, tmp_path, monkeypatch, _fill(folder, 15), changes)

    remedy = _refused(project, outcome, "folder_full")

    assert f"{folder}/ would hold 16 files (limit 15)" in remedy


def _taken_cases() -> list[Any]:
    extras = {"unit_tests/__init__.py": "", "unit_tests/a.md": "a\n", "unit_tests/b.md": "b\n"}
    no_description = {"declared_files": _declared(
        (_answers.SOURCE_PATH, "existing"), (EXISTING_TEST, "existing"))}
    return [
        pytest.param(_fill("unit_tests", 14), None, id="14"),
        pytest.param({**_fill("unit_tests", 14), **extras}, None, id="14-uncounted"),
        pytest.param(_fill("unit_tests", 16), None, id="16-too-full-before"),
        pytest.param(_fill("unit_tests", 15), no_description, id="15-existing-declared"),
    ]


@pytest.mark.parametrize(("files", "changes"), _taken_cases())
def test_a_start_the_commit_would_take_is_not_refused(
        install, tmp_path, monkeypatch, files, changes):
    # covers: DK-900b-1-x
    # angle: boundary
    project, outcome = _start(install, tmp_path, monkeypatch, files, changes)

    assert outcome.status == "waiting_host"


def test_the_limit_is_the_one_of_the_commit_check(install, tmp_path, monkeypatch):
    # covers: DK-900b-1-x
    # angle: discrimination
    path = install.joinpath(*GUARD, "commit_guardian.json")
    config = json.loads(path.read_text(encoding="utf-8"))
    config.setdefault("folder_density", {})["max_files_per_folder"] = 3
    with _other(path, json.dumps(config)):
        project, outcome = _start(install, tmp_path, monkeypatch, _fill("unit_tests", 3))

    remedy = _refused(project, outcome, "folder_full")

    assert "unit_tests/ would hold 4 files (limit 3)" in remedy


@pytest.mark.parametrize(("name", "text", "code"), [
    pytest.param("commit_guardian.json", "{", "folders_not_checked", id="no-verdict"),
    pytest.param("check_folder_density.py", None, "install_incomplete", id="check-missing"),
])
def test_a_start_without_an_answer_of_the_check_is_refused(
        install, tmp_path, monkeypatch, name, text, code):
    # covers: DK-900b-1-x
    # angle: failure
    with _other(install.joinpath(*GUARD, name), text):
        project, outcome = _start(install, tmp_path, monkeypatch, {"notes.txt": "x\n"})

    remedy = _refused(project, outcome, code)

    assert name in remedy
