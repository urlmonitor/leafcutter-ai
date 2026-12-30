"""BO-3500e-2, review findings: web tests that never run, and starts that could only fail later."""

# criterion id: BO-3500e-2
from __future__ import annotations

import json
import shutil
from types import SimpleNamespace

import pytest

from kernel.standalone_agent.errors import OutputRejectedError
from kernel.standalone_agent.families import build_authors
from kernel.standalone_agent.families.build_case import BuildCase
from kernel.standalone_agent.families.build_paths import is_test_path
from scripts.ac_store._done_proof_phase_helpers import _build_raw_results_from_json
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.producers import _web_support as web
from tests.kernel.integration.build_run.producers.test_bo_3500e_2_frontend import (
    DESIGN, ID, SECOND, TAGGED, _propose,
)

pytestmark = pytest.mark.shared_layout_reader

NAME = "web/__tests__/a.test.ts"
TAG = f"  // covers: {ID}\n"
BODY = f"() => {{\n{TAG}  expect(1).toBe(1);\n}});\n"

NEVER_PLAIN = {
    "skip": f'it.skip("b", {BODY}', "todo": f'// covers: {ID}\nit.todo("b");\n',
    "fails": f'it.fails("b", {BODY}', "only": f'it.only("b", {BODY}',
    "test.skip": f'test.skip("b", {BODY}', "chained": f'it.concurrent.skip("b", {BODY}',
    "next line": f'it\n  .skip("b", {BODY}', "optional chain": f'it?.skip("b", {BODY}',
    "describe.skip": f'describe.skip("d", () => {{\n{TAGGED}}});\n',
    "suite": f'suite.skip("d", () => {{\n{TAGGED}}});\n',
    "each": f'it.each([1])("b", {BODY}', "typed each": f'it.each<[number]>([[1]])("b", {BODY}',
    "typed": f'it<Extra>("b", {BODY}', "bracket": f'it["skip"]("b", {BODY}',
    "alias": f'const check = it;\ncheck.skip("b", {BODY}',
    "alias without semicolon": f'const check = it\ncheck("b", {BODY}',
    "taken apart": f'const {{ skip }} = it;\nskip("b", {BODY}',
    "in a list": f'const [check] = [it];\ncheck("b", {BODY}',
    "import alias": f'import {{ it as check }} from "vitest";\ncheck.skip("b", {BODY}',
    "namespace": f'import * as v from "vitest";\nv.test.skip("b", {BODY}',
    "default import": f'import v from "vitest";\nv.test("b", {BODY}',
    "dynamic import": f'const v = await import("vitest");\nv.it.skip("b", {BODY}',
    "global": f'globalThis.it.skip("b", {BODY}',
    "global alias": f'const check = globalThis.test;\ncheck("b", {BODY}',
    "cast": f'(globalThis as Extra).it.skip("b", {BODY}',
    "options": f'it("b", {{ fails: true }}, {BODY}', "no function": f'it("b"); // covers: {ID}\n',
    "function elsewhere": f'it("b", check); // covers: {ID}\n',
    "title from a value": f'it(`b ${{n}}`, {BODY}', "title in a name": f"it(title, {BODY}",
}


@pytest.mark.parametrize("text", NEVER_PLAIN.values(), ids=list(NEVER_PLAIN))
def test_only_plain_test_calls_are_accepted(tmp_path, text):
    # covers: BO-3500e-2
    # angle: discrimination
    with pytest.raises(OutputRejectedError, match="plain"):
        _propose(tmp_path, "test-writer", NAME, TAGGED + text)


@pytest.mark.parametrize("text", [
    f'import {{ describe, expect, it, vi }} from "vitest";\n\ndescribe("badge", () => {{\n{TAGGED}}});\n',
    f'import {{ test }} from "vitest";\ntest("b", async function () {{\n{TAG}}});\n',
    f'it("b", async ({{ expect }}) => {{\n{TAG}  expect(/b/.test("b")).toBe(true);\n}});\n',
    f'it("b", {BODY[:-4]}  render(<p>Buy it now, or test it.</p>);\n}});\n',
    f'const rows = [{{ it: 1, test: 2 }}];\nit(\'b\', ctx => {{\n{TAG}}});\n',
    f'// it.skip is not used; it["skip"] neither\nit("it.skip(", {BODY}',
    f'it("b", {BODY[:-4]}  expect((config as {{ test?: Limits }}).test?.limit).toBe(1);\n}});\n',
    f'import type {{ Mock }} from "vitest";\nimport {{ it, vi }} from "vitest";\n{TAGGED}',
], ids=["describe", "function", "regex test", "words in a page", "keys", "talked about",
        "property", "type import"])
def test_ordinary_vitest_files_are_accepted(tmp_path, text):
    # covers: BO-3500e-2
    # angle: boundary
    _propose(tmp_path, "test-writer", NAME, text)


@pytest.mark.parametrize("line, word", [
    ("const names = rows.map((test) => test.name);", "test"),
    ("const names = rows.map((row, it) => it.name);", "it"),
    ("const names = rows.map((test: Row, at: number): string => test.name);", "test"),
    ("const names = rows.map(it => it.name);", "it"),
    ("function nameOf(suite: Row) { return suite.name; }", "suite"),
    ("const test = rows[0]; const name = test.name;", "test"),
], ids=["parameter", "second", "typed", "without brackets", "function", "variable"])
def test_a_variable_with_the_name_of_a_test_call_is_refused_by_its_name(tmp_path, line, word):
    # covers: BO-3500e-2
    # angle: criterion
    text = f"{TAGGED}{line}\n"
    said = rf"line {text.count(chr(10))}: '{word}' names a variable or parameter.*rename it"
    with pytest.raises(OutputRejectedError, match=said):
        _propose(tmp_path, "test-writer", NAME, text)
    _propose(tmp_path, "test-writer", NAME, TAGGED + line.replace(word, "row_") + "\n")


@pytest.mark.parametrize("line", [
    f'import type {{ Mock }} from "vitest"; it.skip("b", {BODY}',
    f'const own = (test) => test.name;\nit.skip("b", {BODY}',
    f'[it].forEach((test) => test.skip("b", {BODY[:-2]});\n',
    f'const run = (row) => row("b", {BODY[:-2]};\nrun(it);\n',
], ids=["type import", "after a parameter", "handed over", "called with it"])
def test_neither_form_opens_a_way_back_to_a_skipped_test(tmp_path, line):
    # covers: BO-3500e-2
    # angle: discrimination
    with pytest.raises(OutputRejectedError):
        _propose(tmp_path, "test-writer", NAME, TAGGED + line)


@pytest.mark.parametrize("text", [
    f'it("a", () => {{\n  expect(1).toBe(1);\n}});\nconst x = 1; // covers: {ID}\n',
    f'it("a // covers: {ID} b", () => {{\n  expect(1).toBe(1);\n}});\n',
    f'const q = /"/; {SECOND[:-1]} const r = /"/; // covers: {ID}\n',
    f'const said = "it(";\n// covers: {ID}\n',
    f"{TAGGED}const quote = /[\"/]/; {SECOND}",
], ids=["after the end", "in the title", "behind a pattern", "call in a string", "untagged"])
def test_the_tag_must_stand_in_or_directly_above_a_real_test(tmp_path, text):
    # covers: BO-3500e-2
    # angle: discrimination
    with pytest.raises(OutputRejectedError):
        _propose(tmp_path, "test-writer", NAME, text)
    _propose(tmp_path, "test-writer", NAME, f'const said = "it(";\n{TAGGED}')


def test_without_a_designed_folder_a_web_test_stays_below_the_test_folder(tmp_path):
    # covers: BO-3500e-2
    # angle: boundary
    design = [{"name": "test_a"}]
    _propose(tmp_path, "test-writer", NAME, TAGGED, design=design)
    with pytest.raises(OutputRejectedError, match="designed test files"):
        _propose(tmp_path, "test-writer", "web/src/a.test.ts", TAGGED, design=design)


def test_an_existing_web_test_outside_the_targets_is_not_overwritten(tmp_path):
    # covers: BO-3500e-2
    # angle: discrimination
    sup._put(tmp_path / NAME, TAGGED)
    with pytest.raises(OutputRejectedError, match="existing file"):
        _propose(tmp_path, "test-writer", NAME, TAGGED)
    _propose(tmp_path, "test-writer", NAME, TAGGED, targets=(NAME,))


def test_the_test_writer_is_told_the_plain_form():
    # covers: BO-3500e-2
    # angle: criterion
    case = BuildCase(ac=ID, criteria="c", design=DESIGN, targets={}, supplied_tests={},
                     source_hash="h", producer="frontend-coder")
    frame, _ = build_authors.prompt(case, SimpleNamespace(goal="g"), {})
    for told in ("plain", ".skip", ".only", ".todo", ".fails", ".each", "options object"):
        assert told in frame


@pytest.mark.parametrize("name", [
    "web/vitest.setup.ts", "web/vitest.config.ts", "web/vite.config.ts",
    "web/vitest.workspace.ts", "web/src/__mocks__/badge.ts"])
def test_the_coder_never_writes_what_steers_the_tests(tmp_path, name):
    # covers: BO-3500e-2
    # angle: discrimination
    assert is_test_path(name) is True
    with pytest.raises(OutputRejectedError, match="non-test targets"):
        _propose(tmp_path, "frontend-coder", name, f"// {ID}\n", targets=(name,),
                 supplied=(NAME,))
    assert is_test_path("web/src/vitest-badge.ts") is False


@pytest.mark.parametrize("statuses, said", [
    (["passed"], "PASSED"), ([], "PASSED"), (["passed", "skipped"], "FAILED"),
    (["passed", "todo"], "FAILED"), (["pending", "passed"], "FAILED"),
    (["disabled"], "FAILED")])
def test_a_file_with_a_test_that_did_not_run_has_not_passed(tmp_path, statuses, said):
    # covers: BO-3500e-2
    # angle: discrimination
    file = tmp_path / "a.test.ts"
    report = {"testResults": [{"name": str(file), "status": "passed", "assertionResults": [
        {"title": str(number), "status": status} for number, status in enumerate(statuses)]}]}
    assert _build_raw_results_from_json(report) == {str(file.resolve()): said}


def test_the_output_names_the_test_that_did_not_run(tmp_path, capsys):
    # covers: BO-3500e-2
    # angle: criterion
    def report(status, *tests):
        return {"testResults": [{"name": str(tmp_path / "a.test.ts"), "status": status,
                                 "assertionResults": [
                                     {"fullName": f"badge {title}", "title": title, "status": said}
                                     for title, said in tests]}]}
    _build_raw_results_from_json(report("passed", ("one", "passed"), ("two", "skipped"),
                                        ("three", "todo")))
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1 and "a.test.ts" in lines[0]
    assert "badge two (skipped)" in lines[0] and "badge three (todo)" in lines[0]
    assert "badge one" not in lines[0]
    _build_raw_results_from_json(report("passed", ("one", "passed")))
    assert capsys.readouterr().err == ""


def test_the_green_check_refuses_a_test_that_skips_itself(install, tmp_path, monkeypatch):
    # covers: BO-3500e-2
    # angle: real_artifact
    """Real vitest: the text rule cannot see this one, the runner's report can."""
    project = web.make_web_project(install, tmp_path, monkeypatch, real=True)
    third = (f'\nit("third", (ctx) => {{\n  // covers: {ID}\n  ctx.skip();\n'
             '  expect(availability(0)).toBe("nonsense");\n});\n')
    web.answer_with(project, monkeypatch, specs=[{web.SPEC: web.spec() + third}])

    outcome = sup.start(project)

    assert outcome.status == "waiting_human", project.record().failure
    assert project.record().failure.code == "green_gate_failed"
    green = project.step("green_gate").output
    assert green["green"] is False and green["type_errors"] == []
    assert [name.replace("\\", "/").endswith(web.SPEC) for name in green["failing_tests"]] == [
        True]
    assert "review" not in project.nodes()


def _refused(project, monkeypatch, code, *named):
    """The start is refused with the code, names its reason and has claimed nothing."""
    web.answer_with(project, monkeypatch)
    before = web.snapshot(project.workspace)
    assert sup.start(project).status == "failed"
    failure = project.record().failure
    assert (failure.node, failure.code) == ("start", code), failure
    assert all(name in failure.remedy for name in named), failure.remedy
    assert project.calls == [] and web.snapshot(project.workspace) == before


def _entries(**changes):
    kept = [{**entry, "target_dir": "web/__tests__/", "framework": "vitest"}
            for entry in _answers.RECORD["test_spec"]]
    return [*kept, {"name": "the badge in a browser", "target_dir": "web/__tests__/", **changes}]


@pytest.mark.parametrize("framework", ["playwright", "unittest"])
def test_a_design_entry_of_another_framework_is_refused(
        install, tmp_path, monkeypatch, framework):
    # covers: BO-3500e-2
    # angle: discrimination
    project = web.make_web_project(
        install, tmp_path, monkeypatch, changes={"test_spec": _entries(framework=framework)})
    _refused(project, monkeypatch, "requirement_not_producible", "the badge in a browser",
             framework)


def test_a_designed_folder_outside_every_web_project_is_refused(install, tmp_path, monkeypatch):
    # covers: BO-3500e-2
    # angle: discrimination
    entries = _entries(framework="vitest", target_dir="loose/__tests__/")
    project = web.make_web_project(install, tmp_path, monkeypatch, changes={"test_spec": entries})
    _refused(project, monkeypatch, "web_project_missing", "loose/__tests__")


def test_a_missing_vitest_starter_is_refused(install, tmp_path, monkeypatch):
    # covers: BO-3500e-2
    # angle: discrimination
    project = web.make_web_project(install, tmp_path, monkeypatch)
    (project.workspace / "web" / "node_modules" / ".bin" / "vitest").unlink()
    _refused(project, monkeypatch, "web_packages_missing", ".bin/vitest", "npm ci")


def test_a_start_without_node_is_refused(install, tmp_path, monkeypatch):
    # covers: BO-3500e-2
    # angle: failure
    project = web.make_web_project(install, tmp_path, monkeypatch)
    which = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name, *rest, **more: None if name == "node"
                        else which(name, *rest, **more))
    _refused(project, monkeypatch, "node_missing", "node")


@pytest.mark.parametrize("group", ["dependencies", "devDependencies"])
def test_a_package_the_project_names_must_be_installed(install, tmp_path, monkeypatch, group):
    # covers: BO-3500e-2
    # angle: discrimination
    project = web.make_web_project(install, tmp_path, monkeypatch)
    _package_json(project, json.dumps({"name": "web", group: {"react": "1", "@types/node": "1"}}))
    sup._put(project.workspace / "node_modules" / "react" / "package.json", "{}")  # hoisted
    _refused(project, monkeypatch, "web_packages_missing", "@types/node", "npm ci")
    remedy = project.record().failure.remedy
    assert "react" not in remedy


def test_an_unreadable_package_json_is_refused(install, tmp_path, monkeypatch):
    # covers: BO-3500e-2
    # angle: failure
    project = web.make_web_project(install, tmp_path, monkeypatch)
    _package_json(project, "{")
    _refused(project, monkeypatch, "web_project_unreadable", "package.json")


def _package_json(project, text):
    sup._put(project.workspace / "web" / "package.json", text)
    sup.git(project.workspace, "commit", "-q", "-a", "-m", "packages")
    sup.git(project.workspace, "update-ref", "refs/remotes/origin/main", "HEAD")


@pytest.mark.parametrize("ac_id", ["UXP-1000", "UXP-1001-1"])
def test_an_id_the_authors_cannot_take_is_refused_before_the_claim(
        install, tmp_path, monkeypatch, ac_id):
    # covers: BO-3500e-2
    # angle: boundary
    monkeypatch.setattr(_answers, "AC_ID", ac_id)
    monkeypatch.setattr(_answers, "RECORD", {**_answers.RECORD, "id": ac_id})
    path = f"docs/acceptance-criteria/{_answers.COMPONENT}/{ac_id}.yaml"
    monkeypatch.setattr(_answers, "RECORD_PATH", path)
    project = sup.make_project(install, tmp_path)
    sup.scenario(project, monkeypatch)

    assert sup.start(project).status == "failed"

    failure = project.record().failure
    assert (failure.node, failure.code) == ("start", "requirement_id_not_supported"), failure
    assert ac_id in failure.remedy and "letter" in failure.remedy
    assert project.calls == [] and project.requirement()["work_status"] == "todo"
