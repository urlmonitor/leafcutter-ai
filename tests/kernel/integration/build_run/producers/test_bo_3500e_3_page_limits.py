"""BO-3500e-3: the page check is never skipped, code never takes its path, no file leaks."""

# criterion id: BO-3500e-3
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from kernel.graphs.build_run import scripts
from kernel.graphs.build_run.pages import gate as page_gate
from kernel.graphs.workspace_steps import scripts as shared_scripts
from kernel.graphs.run_list import steps as run_steps
from kernel.graphs.runtime import CodeStepAnswer
from kernel.standalone_agent import runner
from kernel.standalone_agent.errors import AdmissionError
from kernel.standalone_agent.families import build_authors, build_pages, profiles
from kernel.standalone_agent.families.build_case import BuildCase
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.producers import _page_support as pages

pytestmark = pytest.mark.shared_layout_reader

CODE = _answers.SOURCE_PATH


def _admit(project, role, *targets, goal="Write the page."):
    assignment = {
        "role": role, "goal": goal, "ac": _answers.AC_ID, "component": _answers.COMPONENT,
        "criteria": _answers.CRITERIA, "targets": list(targets) or [pages.PAGE],
        "role_policy": {"read_roots": ["."], "write_mode": "proposal-only"},
        "limits": {"reads": 25, "tokens": 40000, "seconds": 180}}
    return runner.admit_assignment(
        assignment, workspace=project.workspace, install_root=project.install,
        output_dir=project.workspace / "results").detail


def test_no_linked_file_leads_outside_or_to_a_protected_file(install, tmp_path):
    # covers: BO-3500e-3
    # angle: security
    private = "a line that must stay on this machine"
    outside = tmp_path / "outside"
    sup._put(outside / "secret.md", private)
    named = ["../outside/secret.md", str(outside / "secret.md").replace("\\", "/"),
             "docs/../../outside/secret.md", ".env", ".git/config", "local/notes.md",
             ".leafcutter/config/x.json", "docs", "pic.md"]
    files = {".env": private, "local/notes.md": private,
             ".gitignore": "local/\n", ".leafcutter/config/x.json": private}
    project = pages.make_page_project(
        install, tmp_path / "in", files=files,
        changes={"doc_links": [*({"path": name} for name in named), CODE]})
    (project.workspace / "pic.md").write_bytes(b"\xff\x00" + private.encode())
    if os.name != "nt":
        (project.workspace / "file-link.md").symlink_to(outside / "secret.md")
        (project.workspace / "folder-link").symlink_to(outside, target_is_directory=True)
        named += ["file-link.md", "folder-link/secret.md"]
        record = project.requirement()
        record["doc_links"] = [*named, CODE]
        sup._put(project.workspace / _answers.RECORD_PATH, json.dumps(record))

    case = _admit(project, "how-to-author")

    assert list(case.linked_files) == [CODE]
    assert set(case.left_out_files) == set(named)
    evidence = build_authors.prompt(case, SimpleNamespace(goal="g"), {})[1]
    assert private not in evidence


@pytest.mark.parametrize("role, agent, targets, said", [
    ("test-writer", "how-to-author", [pages.PAGE], "is built by how-to-author"),
    ("python-coder", "how-to-author", [pages.PAGE], "is built by how-to-author"),
    ("reference-author", "documentation-expert", [pages.PAGE], "is built by how-to-author"),
    ("how-to-author", "how-to-author", [pages.PAGE, pages.REFERENCE], "Only the declared page"),
    ("how-to-author", "how-to-author", ["docs/how-to/other.md"], "Only the declared page")])
def test_admission_holds_the_page_to_its_author(install, tmp_path, role, agent, targets, said):
    # covers: BO-3500e-3
    # angle: discrimination
    project = pages.make_page_project(install, tmp_path, changes={"assigned_agent": agent})
    with pytest.raises(AdmissionError, match=said):
        _admit(project, role, *targets)


def test_admission_refuses_a_page_author_on_code_and_a_page_without_waiver(install, tmp_path):
    # covers: BO-3500e-3
    # angle: discrimination
    code = sup.make_project(install, tmp_path / "code")
    with pytest.raises(AdmissionError, match="writes pages"):
        _admit(code, "how-to-author", pages.PAGE)
    page = pages.make_page_project(install, tmp_path / "page", changes={"test_required": True})
    with pytest.raises(AdmissionError, match="test_required must be false"):
        _admit(page, "how-to-author")


def test_a_code_run_never_takes_the_page_path(install, tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: discrimination
    links = {"doc_links": [{"path": "docs/INDEX.md"}], "test_required": False,
             "test_rationale": "a waiver does not make code a page"}
    project = sup.make_project(install, tmp_path, changes=links)
    sup.scenario(project, monkeypatch)
    called = []
    real = shared_scripts.call

    def noted(env, node, script, *args, **kwargs):
        called.append(script)
        return real(env, node, script, *args, **kwargs)

    monkeypatch.setattr(shared_scripts, "call", noted)
    assert sup.start(project).status == "waiting_host", project.record().failure

    assert pages.NO_TEST_STEPS <= set(project.nodes())
    assert scripts.PAGE_CHECK not in called and scripts.FAST_LANE in called
    assert "green" in project.step("green_gate").output
    assert "doc_links" not in project.calls[1]["goal"]
    assert "left_out_files" not in project.step("implement").output
    assert [step.id for step in project.record().steps] == list(run_steps._BUILD)


def test_the_prompt_of_a_code_author_is_unchanged():
    # covers: BO-3500e-3
    # angle: boundary
    for producer in ("python-coder", "frontend-coder"):
        case = BuildCase(ac="AB-1a", criteria="c", design=[], targets={"a": ""},
                         supplied_tests={}, source_hash="h", producer=producer,
                         linked_files={"x": "y"}, left_out_files={"z": "w"})
        frame, evidence = build_authors.prompt(case, SimpleNamespace(goal="g"), {})
        assert set(json.loads(evidence)) == {
            "goal", "ac", "criteria", "design", "targets", "supplied_tests", "source_hash"}
        assert "page" not in frame
        assert "and put the criterion id from the\nevidence in a comment in every file. No run" in frame


def test_the_largest_file_goes_first_and_the_page_never():
    # covers: BO-3500e-3
    # angle: boundary
    case = BuildCase(ac="AB-1a", criteria="c", design=[], targets={pages.PAGE: "x" * 999},
                     supplied_tests={}, source_hash="h", producer="how-to-author",
                     linked_files={"a": "x", "b": "xxx", "c": "xx"})
    order = []
    while (smaller := build_pages.without_largest(case)) is not None:
        order += [name for name in case.linked_files if name not in smaller.linked_files]
        case = smaller
    assert order == ["b", "c", "a"] == list(case.left_out_files)
    assert case.targets == {pages.PAGE: "x" * 999}


@pytest.mark.parametrize("exit_code, answer", [
    (0, {}), (0, {"passed": False, "reasons": []}), (0, {"passed": True, "reasons": ["no"]}),
    (0, {"passed": "yes", "reasons": []}), (1, {"passed": True, "reasons": []}),
    (1, {"passed": False, "reasons": []}), (2, {"passed": False, "reasons": [], "error": "e"}),
    (0, None)])
def test_an_unclear_answer_of_the_page_check_stops_the_run(monkeypatch, exit_code, answer):
    # covers: BO-3500e-3
    # angle: failure
    done = CodeStepAnswer(exit_code, answer, json.dumps(answer), "")
    monkeypatch.setattr(scripts, "call", lambda *args, **kwargs: done)
    with pytest.raises(page_gate.StageStop) as stopped:
        page_gate.page_answer(SimpleNamespace(), "green_gate", Path("w"), pages.PAGE)
    assert stopped.value.code in ("page_not_checked", "no_answer")


@pytest.mark.parametrize("files, said", [
    ({pages.HOME: "# Docs\n"}, "a person maintains"),
    ({".gitignore": "docs/how-to/\n"}, "git ignores docs/how-to/x.md")])
def test_a_page_that_could_never_pass_is_refused_before_the_claim(
        install, tmp_path, monkeypatch, files, said):
    # covers: BO-3500e-3
    # angle: failure
    project = pages.make_page_project(install, tmp_path, files=files)
    pages.answer_with(project, monkeypatch)

    assert sup.start(project).status == "failed"

    failure = pages.failure(project)
    assert (failure.node, failure.code) == ("start", "page_check_would_fail")
    assert said in failure.remedy
    assert project.calls == [] and project.requirement()["work_status"] == "todo"


def test_an_install_without_the_page_check_is_refused(install, tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: failure
    project = pages.make_page_project(install, tmp_path)
    pages.answer_with(project, monkeypatch)
    generator = install / "scripts" / "generate_doc_index.py"
    text = generator.read_bytes()
    generator.unlink()
    try:
        assert sup.start(project).status == "failed"
    finally:
        generator.write_bytes(text)
    assert pages.failure(project).code == "page_not_checked"
    assert "docs/INDEX.md" in pages.failure(project).remedy and project.calls == []
    assert (install / scripts.PAGE_CHECK).is_file() and scripts.PAGE_CHECK in scripts.NEEDED


def test_a_second_draft_that_passes_goes_on(install, tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: seam
    project = pages.make_page_project(install, tmp_path)
    pages.answer_with(project, monkeypatch, {pages.PAGE: pages.HEADINGS}, {pages.PAGE: pages.GOOD})
    assert sup.start(project).status == "waiting_host", pages.failure(project)
    assert [call["role"] for call in project.calls] == [
        "how-to-author", "how-to-author", "pr-reviewer"]
    body = (project.store().run_dir(sup.RUN_ID) / "work" / "pr-body.md").read_text("utf-8")
    assert "page check passed" in body and "Red gate" not in body
    assert f"- {pages.INDEX}" in body


def test_a_cancel_at_the_question_leaves_the_workspace_clean(install, tmp_path, monkeypatch):
    # covers: BO-3500e-3
    # angle: seam
    project = pages.make_page_project(install, tmp_path)
    pages.answer_with(project, monkeypatch, {pages.PAGE: pages.HEADINGS})
    asked = sup.start(project).gate
    outcome = sup.graph().resume_build_run(
        sup.RUN_ID, {"gate_id": asked.gate_id, "action": "cancel"}, install_root=project.install)
    assert outcome.status == "cancelled"
    assert sup.git(project.workspace, "status", "--porcelain") == ""


BASE = {pages.HOME: "# Docs\n\n[badge](how-to/x.md)\n", CODE: "x = 1\n", pages.INDEX: "# Index\n",
        pages.PAGE: pages.GOOD}
FRONT = pages.front()
TEMPLATE = "# Guide\n\n```markdown\n# <Title>\n\nOne sentence describing the group.\n```\n"


@pytest.mark.parametrize("page, fault", [
    ("# Title\n\n<!-- a long\ncomment with words -->\n", "headings"),
    ("Title words\n===========\n\nMore words\n---\n", "headings"),
    ("# T\n\n| Name | Meaning |\n|---|---|\n", "headings"),
    ("# T\n\nOne sentence describing the group.\n", "headings"),
    ("", "headings"),
    (pages.GOOD.replace("\n\n", "\n\n\n") + "\n<!-- new -->\n", "not changed"),
    (pages.GOOD.replace("last_updated: 2026-12-01", "last_updated: 2026-12-30"), "not changed"),
    (pages.GOOD.replace("created: 2026-12-01", "created: 2026-12-30"), "not changed"),
    (pages.GOOD + "\n```npm i``` and more [a](gone.md)\n\n[b](lost.md)\n", "gone.md, lost.md"),
    (pages.GOOD + "\nA comment starts with `<!--`. [a](gone.md)\n", "gone.md"),
    (pages.GOOD + "\nWrite \\`[a](gone.md)\\` as it is.\n", "gone.md"),
    (pages.GOOD + "\nAn unclosed <!-- hides nothing. [a](gone.md)\n", "gone.md"),
    (pages.GOOD + "\n``a ` [a](gone.md)\n", "gone.md"),
    (FRONT + "# T\n\n<!--\n```\nwords in a comment\n```\nmore words\n-->\n", "headings"),
    (pages.GOOD + "\n[a](../../../outside.md)\n", "../../../outside.md"),
    (pages.GOOD + "\n[a][b]\n\n[b]: gone.md\n", "gone.md"),
    (pages.GOOD + '\n<img src="gone.png">\n', "gone.png"),
    (pages.GOOD + "\n![a](<my file.md>)\n", "my file.md"),
    (pages.GOOD + "\n[a](../readme.md)\n", "../readme.md"),
    (pages.GOOD + "\n[a](file:///etc/passwd)\n", "file:///etc/passwd"),
    (pages.GOOD + "\n[a](/scripts/x.py#L1) [b](#here) [c](https://example.invalid/x) "
     "[d](../README.md?x=1 \"title\") [e](..) `[f](gone.md)`\n\n```\n[g](gone.md)\n```\n", ""),
    (pages.GOOD + "\n<!--\n```\n[a](gone.md)\n```\n[b](gone.md)\n--> `` ` [c](gone.md)``\n", ""),
    (FRONT + "# T\n\n| Name | Meaning |\n|---|---|\n| in stock | can be bought |\n", ""),
    (FRONT + "# T\n\n```bash\npython scripts/x.py <name>\n```\n", "")])
def test_what_the_page_check_takes_for_content_and_links(tmp_path, page, fault):
    # covers: BO-3500e-3
    # angle: boundary
    root = pages.make_repository(tmp_path / "repo", {
        **BASE, "docs/how-to/documentation/write-how-to.md": TEMPLATE})
    sup._put(root / pages.PAGE, page)
    code, answer = pages.run_check(root)
    if fault:
        assert code == 1 and any(fault in reason for reason in answer["reasons"]), answer
    else:
        assert (code, answer["reasons"]) == (0, [])


def test_a_change_after_a_comment_mark_in_code_is_a_change(tmp_path):
    # covers: BO-3500e-3
    # angle: boundary
    before = pages.GOOD + "\nA comment starts with `<!--`. Old words.\n"
    root = pages.make_repository(tmp_path / "repo", {**BASE, pages.PAGE: before})
    sup._put(root / pages.PAGE, before.replace("Old", "New"))
    assert pages.run_check(root) == (0, {"passed": True, "reasons": []})
    sup._put(root / pages.PAGE, before.replace("# How", "created: 2026-12-30\n\n# How", 1))
    assert pages.run_check(root)[0] == 0, "only the date in the frontmatter does not count"


RECORD_FILE = "docs/acceptance-criteria/ui/AB-1a.yaml"


@pytest.mark.parametrize("path, text, counts", [
    ("docs/a/b.md", "[x](../how-to/x.md#part)\n", True),
    ("README.md", "[x][y]\n\n[y]: docs/how-to/x.md\n", True),
    (RECORD_FILE, "id: AB-1a\ndoc_links:\n- path: docs/how-to/x.md\n", True),
    (RECORD_FILE, "id: AB-1a\nstatus: superseded\ndoc_links:\n- path: docs/how-to/x.md\n", False),
    (RECORD_FILE, "id: AB-1a\ndeclared_files:\n- path: docs/how-to/x.md\n", False),
    ("README.md", "Only named: docs/how-to/x.md and `[x](docs/how-to/x.md)`\n", False),
    ("README.md", "<!-- [x](docs/how-to/x.md) -->\n", False),
    ("docs/list.md", "<!-- AUTO-GENERATED, do not edit -->\n[x](how-to/x.md)\n", False),
    ("docs/a.md", "> Do not edit the tables below by hand.\n\n[x](how-to/x.md)\n", True),
    ("docs/a.md", "> This file is generated; do not edit it.\n\n[x](how-to/x.md)\n", False),
    ("docs/roadmap.md", "[x](how-to/x.md)\n", False),
    ("changelogs/a.md", "[x](../docs/how-to/x.md)\n", False),
    (".claude/a.md", "[x](../docs/how-to/x.md)\n", False),
    (pages.PAGE, "[x](x.md)\n", False)])
def test_which_link_to_the_page_counts(tmp_path, path, text, counts):
    # covers: BO-3500e-3
    # angle: discrimination
    root = pages.make_repository(tmp_path / "repo", {
        pages.HOME: "# Docs\n", CODE: "x = 1\n", path: text})
    sup._put(root / pages.PAGE, pages.GOOD)
    assert pages.run_check(root)[0] == (0 if counts else 1)
    assert pages.run_check(root, "--before-start")[0] == (0 if counts else 1)


def test_a_link_the_run_added_itself_does_not_count(tmp_path):
    # covers: BO-3500e-3
    # angle: discrimination
    root = pages.make_repository(tmp_path / "repo", {pages.HOME: "# Docs\n", CODE: "x = 1\n"})
    sup._put(root / pages.PAGE, pages.GOOD)
    sup._put(root / pages.HOME, "[x](how-to/x.md)\n")
    assert pages.run_check(root)[0] == 1


def test_a_folder_that_is_no_repository_is_not_checked(tmp_path):
    # covers: BO-3500e-3
    # angle: failure
    sup._put(tmp_path / pages.PAGE, pages.GOOD)
    code, answer = pages.run_check(tmp_path)
    assert (code, answer["passed"]) == (2, False) and answer["error"]


def test_the_offline_stand_in_never_passes_for_a_page():
    # covers: BO-3500e-3
    # angle: failure
    profile = profiles.PROFILES["how-to-author"]
    case = BuildCase(ac="AB-1a", criteria="c", design=[], targets={pages.PAGE: "# T\n"},
                     supplied_tests={}, source_hash="h", producer="how-to-author")
    payload, files, _ = build_authors.scripted(profile, case)
    assert payload["evidence"]["available"] is False and "consumed_tests" not in payload
    assert files[0].data.startswith("# T\n<!-- AB-1a")
