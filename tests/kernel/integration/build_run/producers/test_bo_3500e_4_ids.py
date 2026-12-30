"""BO-3500e-4: a build run also takes requirement ids without a letter part, such as UXP-1001."""

# criterion id: BO-3500e-4
from __future__ import annotations

from pathlib import Path
import re

import pytest

from kernel.standalone_agent import schemas
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.producers import _web_support as web

pytestmark = pytest.mark.shared_layout_reader

NAMES = ("build-assignment", "build-input")
STORE = Path(__file__).resolve().parents[5] / "docs" / "acceptance-criteria"


def _use(monkeypatch, ac_id):
    """Give the plant-shop requirement another id."""
    old = _answers.AC_ID
    monkeypatch.setattr(_answers, "_HEADER", _answers._HEADER.replace(old, ac_id))
    monkeypatch.setattr(web, "AFTER", web.AFTER.replace(old, ac_id))
    monkeypatch.setattr(web, "AC_ID", ac_id)
    monkeypatch.setattr(_answers, "RECORD", {**_answers.RECORD, "id": ac_id})
    path = f"docs/acceptance-criteria/{_answers.COMPONENT}/{ac_id}.yaml"
    monkeypatch.setattr(_answers, "RECORD_PATH", path)
    monkeypatch.setattr(_answers, "AC_ID", ac_id)


@pytest.mark.parametrize("ac_id", ["UXP-1001", "UXP-1001-1"])
def test_a_requirement_without_a_letter_part_is_built_to_its_pull_request(
        install, tmp_path, monkeypatch, ac_id):
    # covers: BO-3500e-4
    # angle: reachability
    """The start takes the id and the run reaches the wait for its pull request."""
    _use(monkeypatch, ac_id)
    project = sup.make_project(install, tmp_path)
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project)

    assert outcome.status == "waiting_host", project.record().failure
    requirement = project.requirement()
    assert requirement["id"] == ac_id and requirement["work_status"] == "done"
    message = sup.git(project.workspace, "log", "-1", "--format=%B")
    assert ac_id in message
    files = sup.git(project.workspace, "show", "--name-only", "--format=", "HEAD")
    assert _answers.RECORD_PATH in files.replace("\\", "/").splitlines()


def test_a_front_end_requirement_without_a_letter_part_is_built(install, tmp_path, monkeypatch):
    # covers: BO-3500e-4
    # angle: criterion
    """A front-end requirement without a letter part is built as a Python one is."""
    _use(monkeypatch, "UXP-1001")
    project = web.make_web_project(install, tmp_path, monkeypatch)
    web.answer_with(project, monkeypatch)

    outcome = sup.start(project)

    assert outcome.status == "waiting_host", project.record().failure
    assert project.requirement()["work_status"] == "done"
    files = sup.git(project.workspace, "show", "--name-only", "--format=", "HEAD")
    names = files.replace("\\", "/").splitlines()
    assert web.SPEC in names and web.SOURCE in names


def _store_ids() -> list[str]:
    ids = []
    for path in sorted(STORE.rglob("*.yaml")):
        text = path.read_text(encoding="utf-8", errors="replace")
        pattern = rf"(?m)^id:\s*['\"]?{re.escape(path.stem)}['\"]?\s*$"
        if re.search(pattern, text):
            ids.append(path.stem)
    return ids


def test_every_id_of_the_requirement_store_is_taken(install):
    # covers: BO-3500e-4
    # angle: real_artifact
    """Both the assignment and the input take every id of the real store."""
    ids = _store_ids()
    assert "UXP-1001" in ids and "KM-KGS-100b-1" in ids
    for name in NAMES:
        pattern = schemas.load_schema(install, name)["properties"]["ac"]["pattern"]
        refused = [one for one in ids if re.search(pattern, one) is None]
        assert refused == [], (name, refused[:20])


@pytest.mark.parametrize("ac_id", ["UXP-1001_1", "UXP-1001-", "uxp-1001"])
def test_an_id_the_store_does_not_take_is_refused_before_the_claim(
        install, tmp_path, monkeypatch, ac_id):
    # covers: BO-3500e-4
    # angle: discrimination
    """An id outside the store's form is refused by name; nothing is claimed or paid for."""
    _use(monkeypatch, ac_id)
    project = sup.make_project(install, tmp_path)
    sup.scenario(project, monkeypatch)

    assert sup.start(project).status == "failed"

    failure = project.record().failure
    assert (failure.node, failure.code) == ("start", "requirement_id_not_supported"), failure
    assert ac_id in failure.remedy and "letter part" not in failure.remedy
    assert project.calls == [] and project.requirement()["work_status"] == "todo"


@pytest.mark.parametrize("ac_id", ["AB-100a-1-ii", "AB2-100a", "AB-100ab-1"])
def test_an_id_taken_before_is_still_taken(install, ac_id):
    # covers: BO-3500e-4
    # angle: boundary
    """Ids a build run took before are still taken by both schemas."""
    for name in NAMES:
        pattern = schemas.load_schema(install, name)["properties"]["ac"]["pattern"]
        assert re.search(pattern, ac_id) is not None, (name, ac_id)
