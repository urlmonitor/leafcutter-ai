"""BO-3500e-3: a how-to or reference page is built by its author and checked by a script."""

# criterion id: BO-3500e-3
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from kernel.standalone_agent.families import build_authors
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.producers import _page_support as pages

pytestmark = pytest.mark.shared_layout_reader

CODE = _answers.SOURCE_PATH


def _links(*paths):
    return {"doc_links": [{"path": path, "relationship": "related"} for path in paths]}


def _evidence(case):
    """What a live call would send for this case."""
    return json.loads(build_authors.prompt(case, SimpleNamespace(goal="g"), {})[1])


def test_the_page_author_reads_the_linked_files(install, tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: criterion
    project = pages.make_page_project(install, tmp_path / "read", changes=_links(CODE, pages.PAGE))
    author = pages.answer_with(project, monkeypatch)

    assert sup.start(project).status != "failed", pages.failure(project)

    case = author.cases[0]
    assert case.linked_files == {CODE: _answers.BEFORE} and case.left_out_files == {}
    assert _evidence(case)["linked_files"] == {CODE: _answers.BEFORE}
    assert list(case.targets) == [pages.PAGE]

    writing = pages.make_page_project(install, tmp_path / "write", changes=_links(CODE))
    pages.answer_with(writing, monkeypatch, {pages.PAGE: pages.GOOD, CODE: "x = 1\n"})
    before = (writing.workspace / CODE).read_bytes()
    assert sup.start(writing).status == "failed"
    assert pages.failure(writing).code == "output_rejected"
    assert CODE in pages.failure(writing).remedy
    assert (writing.workspace / CODE).read_bytes() == before
    assert not (writing.workspace / pages.PAGE).exists()


def test_what_does_not_fit_is_left_out_and_named(install, tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: boundary
    protected = ".leafcutter/config/settings.json"
    big, missing = "docs/big.md", "docs/nowhere.md"
    page = "# Badge\n\n" + "An old sentence on the badge.\n" * 200
    project = pages.make_page_project(
        install, tmp_path, changes=_links(big, CODE, missing, protected),
        files={big: "word " * 100_000, protected: '{"token": "t"}\n', pages.PAGE: page})
    author = pages.answer_with(project, monkeypatch)

    assert sup.start(project).status != "failed", pages.failure(project)

    case = author.cases[0]
    assert case.linked_files == {CODE: _answers.BEFORE}
    assert case.targets == {pages.PAGE: page}
    assert set(case.left_out_files) == {big, missing, protected}
    assert "allowance" in case.left_out_files[big]
    assert "missing" in case.left_out_files[missing]
    assert "protected" in case.left_out_files[protected]
    assert _evidence(case)["left_out_files"] == case.left_out_files
    assert project.step("implement").output["left_out_files"] == case.left_out_files


@pytest.mark.parametrize("agent, page, role", [
    ("documentation-expert", pages.REFERENCE, "reference-author"),
    ("documentation-expert", pages.PAGE, "how-to-author"),
    ("how-to-author", pages.PAGE, "how-to-author"),
    ("reference-author", pages.REFERENCE, "reference-author"),
    ("how-to-author", pages.REFERENCE, "reference-author")])
def test_the_folder_decides_the_author_and_only_the_page_is_written(
        install, tmp_path, monkeypatch, agent, page, role):
    # covers: BO-3500e-3
    # angle: criterion
    declared = {"assigned_agent": agent, "declared_files": [{"path": page}]}
    project = pages.make_page_project(install, tmp_path / "good", changes=declared)
    pages.answer_with(project, monkeypatch, {page: pages.GOOD})
    assert sup.start(project).status != "failed", pages.failure(project)
    assert [call["role"] for call in project.calls] == [role, "pr-reviewer"]
    assert project.calls[0]["targets"] == [page]

    second = pages.make_page_project(install, tmp_path / "second", changes=declared)
    pages.answer_with(second, monkeypatch, {page: pages.GOOD, "docs/how-to/y.md": pages.GOOD})
    assert sup.start(second).status == "failed"
    assert "docs/how-to/y.md" in pages.failure(second).remedy
    assert not (second.workspace / page).exists()

    elsewhere = pages.make_page_project(install, tmp_path / "adr", changes={
        **declared, "declared_files": [{"path": "docs/adr/x.md"}]})
    pages.answer_with(elsewhere, monkeypatch)
    assert sup.start(elsewhere).status == "failed"
    assert "docs/adr/x.md" in pages.failure(elsewhere).remedy
    assert elsewhere.calls == []


def test_a_page_build_runs_without_tests_and_calls_two_models(install, tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: reachability
    project = pages.make_page_project(install, tmp_path)
    pages.answer_with(project, monkeypatch)

    assert sup.start(project).status == "waiting_host", pages.failure(project)

    steps = [(step.node_id, step.node_kind) for step in project.steps()]
    assert steps == [
        ("assemble_context", "code"), ("implement", "model"), ("green_gate", "code"),
        ("review", "model"), ("changelog_entry", "code"), ("stage_knowledge", "code"),
        ("mark_done", "code"), ("commit", "code"), ("catch_up_with_main", "code"),
        ("push", "code")]
    assert not pages.NO_TEST_STEPS & set(project.nodes())
    assert project.step("green_gate").output == {"passed": True, "reasons": []}
    assert "test_files" not in project.step("implement").state_keys_read
    record = project.requirement()
    assert (record["work_status"], record["covered_by"]) == ("done", [])
    shown = {step.id: step.label for step in project.record().steps}
    assert not pages.NO_TEST_STEPS & set(shown)
    assert shown["green_gate"] == "Check the page"


BASE = {pages.HOME: "# Docs\n\n[badge](how-to/x.md)\n", CODE: _answers.BEFORE,
        pages.INDEX: "# Index\n"}
ONLY_INDEX = {pages.HOME: "# Docs\n", CODE: _answers.BEFORE,
              pages.INDEX: "# Index\n\n[x](how-to/x.md)\n"}


@pytest.mark.parametrize("base, page, reason", [
    ({**BASE, pages.PAGE: pages.GOOD}, pages.GOOD, "was not changed"),
    (BASE, pages.HEADINGS, "only headings and template text"),
    (BASE, pages.GOOD + "\nSee [more](missing.md).\n", "do not resolve: missing.md"),
    (ONLY_INDEX, pages.GOOD, "a person maintains"),
    (BASE, pages.GOOD, ""),
], ids=["unchanged", "headings and template", "broken link", "only the index", "good"])
def test_each_condition_of_the_page_check(tmp_path, base, page, reason):
    # covers: BO-3500e-3
    # angle: discrimination
    # must_catch: drop the page-changed condition; drop the content condition
    # must_catch: drop the links-resolve condition; drop the hand-maintained link condition
    # must_catch: the gate always allows
    root = pages.make_repository(tmp_path / "repo", base)
    sup._put(root / pages.PAGE, page)
    index = (root / pages.INDEX).read_text(encoding="utf-8")

    code, answer = pages.run_check(root)

    now = (root / pages.INDEX).read_text(encoding="utf-8")
    if reason:
        assert (code, answer["passed"]) == (1, False)
        assert len(answer["reasons"]) == 1 and reason in answer["reasons"][0]
        assert now == index
    else:
        assert (code, answer) == (0, {"passed": True, "reasons": []})
        assert "how-to/x.md" in now and "Read a plant badge." in now


def test_a_failed_page_check_goes_back_once_then_asks(install, tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: failure
    project = pages.make_page_project(install, tmp_path)
    pages.answer_with(project, monkeypatch, {pages.PAGE: pages.HEADINGS})

    outcome = sup.start(project)

    assert outcome.status == "waiting_human"
    assert project.nodes().count("implement") == 2
    assert [call["role"] for call in project.calls] == ["how-to-author", "how-to-author"]
    assert "only headings and template text" not in project.calls[0]["goal"]
    assert "only headings and template text" in project.calls[1]["goal"]
    assert list(outcome.gate.choices) == ["retry", "redraft", "cancel"]
    assert outcome.gate.gate_id == "gate_green_gate"
    packet = project.store().load_interaction(sup.RUN_ID, outcome.gate.interaction_id)
    said = packet.question + " ".join(choice.consequences for choice in packet.choices)
    assert "page check failed" in packet.question and "only headings" in packet.question
    assert "test" not in said.replace("template", "") and "code" not in said
    assert pages.failure(project).code == "page_check_failed"
    assert sup.git(project.workspace, "status", "--porcelain", "--", pages.INDEX) == ""


def test_the_index_is_part_of_the_commit(install, tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: real_artifact
    project = pages.make_page_project(install, tmp_path)
    pages.answer_with(project, monkeypatch)
    before = project.head()

    assert sup.start(project).status == "waiting_host", pages.failure(project)

    root = project.workspace
    made = sup.git(root, "log", "--format=%H", f"{before}..HEAD").split()
    held = set(sup.git(root, "show", "--name-only", "--format=", made[-1]).split())
    assert {pages.PAGE, pages.INDEX, _answers.RECORD_PATH} <= held
    others = held - {pages.PAGE, pages.INDEX, _answers.RECORD_PATH}
    assert all(name.startswith("changelogs/") for name in others), held
    assert "how-to/x.md" in sup.git(root, "show", f"{made[-1]}:{pages.INDEX}")
    assert len([one for one in made if pages.PAGE in sup.git(
        root, "show", "--name-only", "--format=", one)]) == 1
    assert sup.git(root, "status", "--porcelain") == ""


def test_a_high_review_finding_stops_a_page_run(install, tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: seam
    """As for code (DK-900b-1-xviii): twice back to the author; then it stops and asks a person."""
    project = pages.make_page_project(install, tmp_path)
    author = pages.answer_with(project, monkeypatch)
    pages.review_says(monkeypatch, "the page names a button the shop does not have")
    before = project.head()

    outcome = sup.start(project)

    assert (outcome.status, outcome.gate.gate_id) == ("waiting_human", "gate_review")
    assert author.roles == ["build.propose-how-to"] * 3
    told = [call["goal"] for call in project.calls if call["role"] == "how-to-author"]
    assert "a button the shop does not have" in told[1]
    assert project.head() == before
    assert "commit" not in project.nodes()


@pytest.mark.parametrize("changes, named", [
    ({"test_required": None}, "test_required"),
    ({"test_required": True}, "test_required"),
    ({"test_required": 0}, "test_required"),
    ({"test_rationale": "  \n"}, "test_rationale"),
    ({"test_rationale": None}, "test_rationale"),
    ({"declared_files": [{"path": pages.PAGE}, {"path": pages.REFERENCE}]}, pages.REFERENCE),
    ({"declared_files": [{"path": pages.PAGE}, {"path": CODE}]}, CODE),
    ({"declared_files": [{"path": CODE}]}, CODE),
    ({"declared_files": []}, "nothing"),
], ids=["no test_required", "true", "zero", "blank reason", "no reason", "two pages",
        "page and code", "a .py file", "no file"])
def test_a_page_requirement_without_its_waiver_is_refused(
        install, tmp_path, monkeypatch, changes, named):
    # covers: BO-3500e-3
    # angle: discrimination
    # must_catch: drop the test_required condition; drop the test_rationale condition
    # must_catch: drop the one-page condition
    project = pages.make_page_project(install, tmp_path, changes=changes)
    pages.answer_with(project, monkeypatch)
    record = (project.workspace / _answers.RECORD_PATH).read_bytes()

    outcome = sup.start(project)

    assert outcome.status == "failed"
    failure = pages.failure(project)
    assert failure.node == "start"
    assert failure.code in ("page_without_waiver", "requirement_not_producible")
    assert named in failure.remedy
    assert project.calls == []
    assert (project.workspace / _answers.RECORD_PATH).read_bytes() == record
    assert not (project.workspace / pages.PAGE).exists()
