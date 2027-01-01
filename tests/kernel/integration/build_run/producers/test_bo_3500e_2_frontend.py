"""BO-3500e-2: a front-end requirement is built by frontend-coder with vitest tests."""

# criterion id: BO-3500e-2
from __future__ import annotations

import shutil
from types import SimpleNamespace

import pytest

from kernel.graphs.build_run import gate_steps
from kernel.standalone_agent import runner
from kernel.standalone_agent.errors import AdmissionError, OutputRejectedError
from kernel.standalone_agent.families import build_authors, build_checks, build_family, profiles
from kernel.standalone_agent.families.build_case import BuildCase
from kernel.standalone_agent.families.build_paths import is_new_test_file, is_test_path
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.producers import _web_support as web

pytestmark = pytest.mark.shared_layout_reader

ID = _answers.AC_ID
DESIGN = [{"name": "test_a", "target_dir": "web/__tests__/"}]
TAGGED = f'it("test_a", () => {{\n  // covers: {ID}\n  expect(1).toBe(1);\n}});\n'
SECOND = 'test("test_b", () => {\n  expect(2).toBe(2);\n});\n'


def _propose(tmp_path, role, name, text, *, producer="frontend-coder", targets=(),
             design=None, supplied=()):
    """Run the whole boundary check on a batch of one proposed file."""
    profile = profiles.PROFILES[role]
    case = BuildCase(
        ac=ID, criteria="c", design=(DESIGN if design is None else design)
        if profile.needs_design else [],
        targets=dict.fromkeys(targets, ""), supplied_tests=dict.fromkeys(supplied, ""),
        source_hash="h", producer=producer)
    admitted = SimpleNamespace(
        profile=profile, detail=case, workspace=tmp_path, output_target=tmp_path / "out")
    payload = {profile.files_key: [name], profile.evidence_key: {"available": False}}
    if profile.needs_supplied_tests:
        payload["consumed_tests"] = list(supplied)
    candidate = SimpleNamespace(
        result=SimpleNamespace(output_payload=payload),
        proposals=[SimpleNamespace(filename=name, data=text)])
    build_checks.check(admitted, candidate, [name])


@pytest.mark.parametrize("name, text", [
    ("web/__tests__/a.test.ts", TAGGED),
    ("web/__tests__/a.test.tsx", TAGGED),
    ("web/__tests__/deeper/a.test.ts", f"// covers: AB-1, {ID}\n{SECOND}"),
    ("web/__tests__/a.test.ts", f'// it("is only talked about")\n{TAGGED}'),
], ids=["ts", "tsx", "tag above, among others", "talked about in a comment"])
def test_web_tests_are_accepted_only_with_the_right_name_folder_and_tag(tmp_path, name, text):
    # covers: BO-3500e-2
    # angle: criterion
    _propose(tmp_path, "test-writer", name, text)

    for other, content in (
            ("web/__tests__/a.spec.ts", text), ("web/__tests__/a.ts", text),
            ("web/__tests__/.test.ts", text), ("web/src/a.test.ts", text),
            ("unit_tests/test_a.py", f"# covers: {ID}\ndef test_a():\n    pass\n"),
            (name, f"// covers: {ID}\nexport const a = 1;\n"),
            (name, f'// covers: {ID}\n// it("is only talked about")\n'),
            (name, f"// {ID}\n{SECOND}"),
            (name, text.replace(ID, f"{ID}-i")),
            (name, text + SECOND)):
        with pytest.raises(OutputRejectedError):
            _propose(tmp_path, "test-writer", other, content)


def test_the_coder_never_writes_a_test_file(tmp_path):
    # covers: BO-3500e-2
    # angle: discrimination
    # must_catch: drop the __tests__ condition; drop the declared-targets condition; drop the is_test_path condition
    for name in ("web/__tests__/helpers.ts", "web/src/a.test.tsx", "web/src/a.spec.ts"):
        assert is_test_path(name) is True, name
    assert is_test_path("web/src/a.ts") is False

    source, spec = "web/src/badge.ts", "web/__tests__/badge.test.ts"
    given = {"targets": (source, spec), "supplied": (spec,)}
    _propose(tmp_path, "frontend-coder", source, f"// {ID}\n", **given)
    for name in (spec, "web/src/other.ts"):
        with pytest.raises(OutputRejectedError, match="assigned non-test targets"):
            _propose(tmp_path, "frontend-coder", name, f"// {ID}\n", **given)


@pytest.mark.parametrize("specs, codes, node", [
    (None, [{"web/package.json": f'{{"name": "{ID}"}}\n'}], "implement"),
    (None, [{web.SOURCE: web.AFTER, web.SPEC: web.spec()}], "implement"),
    ([{web.SPEC: web.spec().replace("covers:", "about")}], None, "write_failing_tests"),
], ids=["a json file", "a test beside the source", "a test without a tag"])
def test_a_refused_reply_writes_nothing(install, tmp_path, monkeypatch, specs, codes, node):
    # covers: BO-3500e-2
    # angle: failure
    project = web.make_web_project(install, tmp_path, monkeypatch)
    authors = web.answer_with(project, monkeypatch, specs=specs, codes=codes)

    outcome = sup.start(project)

    failure = project.record().failure
    assert (outcome.status, failure.node, failure.code) == ("failed", node, "output_rejected")
    kinds = [kind for kind, _ in authors.seen]
    # a test without its tag is an incomplete answer, asked for once more (DK-900b-2-ix)
    # a coder's forbidden or undeclared file is asked for once more too (DK-900b-2-xii)
    again = ["new-tests"] if node == "write_failing_tests" else ["targets", "targets"]
    assert kinds == ["new-tests", *again]
    assert web.snapshot(project.workspace) == authors.seen[-1][1]


def _built(install, tmp_path, monkeypatch, *, real):
    """A run whose first code draft passes the tests with a type error; the second is right."""
    project = web.make_web_project(install, tmp_path, monkeypatch, real=real)
    web.answer_with(project, monkeypatch,
                    codes=[{web.SOURCE: web.WRONGLY_TYPED}, {web.SOURCE: web.AFTER}])
    outcome = sup.start(project)
    assert outcome.status == "waiting_host", project.record().failure
    return project


def _same_gates_as_python(project):
    """What every gate answered, and what was committed."""
    red = project.step("red_gate").output
    assert (red["gate_passed"], len(red["red"])) == (True, 1), red
    assert red["red"][0]["nodeid"].replace("\\", "/").endswith(web.SPEC)
    first, second = (step.output for step in project.steps() if step.node_id == "green_gate")
    assert (first["green"], first["failing_tests"]) == (False, []), first
    assert "error TS2322" in "\n".join(first["type_errors"]), first
    assert (second["green"], second["coverage_ok"], second["type_errors"]) == (True, True, [])
    wrong = project.step("wrong_version_check").output
    assert (wrong["gate_passed"], wrong["stopped_at"]) == (True, None), wrong
    assert wrong["writer"]["written"] is True and wrong["verdict"]["applicable"] is True
    assert [call["role"] for call in project.calls][:3] == [
        "test-writer", "frontend-coder", "frontend-coder"]
    assert sup.git(project.workspace, "rev-list", "--count", "origin/main..HEAD").strip() == "1"
    committed = sup.git(project.workspace, "show", "--name-only", "--format=", "HEAD").split()
    assert {web.SPEC, web.SOURCE} <= set(committed)
    assert project.requirement()["work_status"] == "done"


def test_a_web_build_passes_the_same_gates(install, tmp_path, monkeypatch):
    # covers: BO-3500e-2
    # angle: reachability
    _same_gates_as_python(_built(install, tmp_path, monkeypatch, real=False))


def test_a_web_build_passes_the_same_gates_with_the_real_packages(install, tmp_path, monkeypatch):
    # covers: BO-3500e-2
    # angle: real_artifact
    """The real vitest and TypeScript of leafcutter-web; without them this fails, never skips."""
    _same_gates_as_python(_built(install, tmp_path, monkeypatch, real=True))


@pytest.mark.parametrize("missing", ["vitest", "typescript"])
def test_missing_packages_are_refused_before_the_claim(install, tmp_path, monkeypatch, missing):
    # covers: BO-3500e-2
    # angle: discrimination
    # must_catch: drop the vitest condition; drop the typescript condition; the gate always allows
    project = web.make_web_project(install, tmp_path, monkeypatch)
    web.answer_with(project, monkeypatch)
    shutil.rmtree(project.workspace / "web" / "node_modules" / missing)
    before = web.snapshot(project.workspace)

    outcome = sup.start(project)

    failure = project.record().failure
    assert (outcome.status, failure.code) == ("failed", "web_packages_missing"), failure
    assert "npm ci" in failure.remedy and missing in failure.remedy and "web" in failure.remedy
    assert project.calls == []
    assert web.snapshot(project.workspace) == before
    assert project.requirement()["work_status"] == "todo"


@pytest.mark.parametrize("place", ["root", "no type check"])
def test_packages_are_looked_for_where_the_checks_look(install, tmp_path, monkeypatch, place):
    # covers: BO-3500e-2
    # angle: boundary
    project = web.make_web_project(install, tmp_path, monkeypatch)
    web.answer_with(project, monkeypatch)
    folder = project.workspace / "web"
    if place == "root":
        shutil.move(folder / "node_modules", project.workspace / "node_modules")
    else:
        shutil.rmtree(folder / "node_modules" / "typescript")
        sup.git(project.workspace, "rm", "-q", "web/tsconfig.json")
        sup.git(project.workspace, "commit", "-q", "-m", "no types")
        sup.git(project.workspace, "update-ref", "refs/remotes/origin/main", "HEAD")
    monkeypatch.setattr(runner, "admit_assignment", _stop)

    sup.start(project)

    assert project.record().failure.code == "assignment_refused"


def _stop(*_args, **_kwargs):
    message = "the start checks have passed"
    raise AdmissionError(message)


def test_a_web_file_outside_every_web_project_is_refused(install, tmp_path, monkeypatch):
    # covers: BO-3500e-2
    # angle: failure
    declared = [{"path": "loose/a.ts", "state": "new"}]
    project = web.make_web_project(
        install, tmp_path, monkeypatch, changes={"declared_files": declared})
    web.answer_with(project, monkeypatch)

    sup.start(project)

    failure = project.record().failure
    assert failure.code == "web_project_missing" and "loose" in failure.remedy
    assert project.calls == []


@pytest.mark.parametrize("path, in_suite, new_test", [
    ("unit_tests/test_a.py", True, True), ("tests/kernel/test_a.py", True, True),
    ("unit_tests/helpers.py", True, False), ("unit_tests/conftest.py", True, False),
    ("scripts/test_a.py", True, False), ("scripts/a_test.py", True, False),
    ("more_tests/a.py", True, False), ("scripts/a.py", False, False),
    ("scripts/tests_a.py", False, False), ("unit_tests/a.test.py", True, False)])
def test_python_rules_are_unchanged(path, in_suite, new_test):
    # covers: BO-3500e-2
    # angle: boundary
    assert is_test_path(path) is in_suite
    assert is_new_test_file(path, ()) is new_test
    assert is_new_test_file(path, ("unit_tests/",)) is (
        new_test and path.startswith("unit_tests/"))
    for design in ([], DESIGN):
        case = BuildCase(ac=ID, criteria="c", design=design, targets={"web/a.ts": ""},
                         supplied_tests={}, source_hash="h", producer="python-coder")
        frame, _ = build_authors.prompt(case, SimpleNamespace(goal="g"), {})
        assert ("lists to that file's complete new text. Write Python only, and put the "
                "criterion id from the\nevidence in a comment in every file.") in frame


def test_a_python_requirement_takes_no_web_test(tmp_path):
    # covers: BO-3500e-2
    # angle: discrimination
    with pytest.raises(OutputRejectedError, match="designed test files"):
        _propose(tmp_path, "test-writer", "web/__tests__/a.test.ts", TAGGED,
                 producer="python-coder")
    _propose(tmp_path, "test-writer", "unit_tests/test_a.py",
             f"# {ID}\ndef test_a():\n    pass\n", producer="python-coder", design=[])
    with pytest.raises(AdmissionError, match="not valid Python"):
        build_family._check_has_test({"web/__tests__/a.test.ts": TAGGED}, "python-coder")


def test_the_test_writer_is_told_to_write_vitest_tests():
    # covers: BO-3500e-2
    # angle: criterion
    given = {"ac": ID, "criteria": "c", "targets": {"web/a.ts": ""}, "source_hash": "h",
             "producer": "frontend-coder"}
    frame, _ = build_authors.prompt(
        BuildCase(design=DESIGN, supplied_tests={}, **given), SimpleNamespace(goal="g"), {})
    for told in ("vitest", ".test.ts or .test.tsx", f"// covers: {ID}", "title"):
        assert told in frame
    assert "Python" not in frame and ".css" not in frame
    frame, _ = build_authors.prompt(
        BuildCase(design=[], supplied_tests={"web/__tests__/a.test.ts": TAGGED}, **given),
        SimpleNamespace(goal="g"), {})
    assert "Write only .ts, .tsx, .css files," in frame


def _admit(project, role, **changes):
    """Admit one standalone assignment on the project's stored record."""
    assignment = {
        "role": role, "goal": "Build it.", "ac": ID, "component": _answers.COMPONENT,
        "criteria": _answers.CRITERIA, "targets": [web.SOURCE], "supplied_tests": [],
        "role_policy": {"read_roots": ["."], "write_mode": "proposal-only"},
        "limits": {"reads": 25, "tokens": 40000, "seconds": 180}, **changes}
    return runner.admit_assignment(
        assignment, workspace=project.workspace, install_root=project.install,
        output_dir=project.workspace / "results")


def test_the_offline_authors_answer_a_web_case_within_the_rules(install, tmp_path, monkeypatch):
    # covers: BO-3500e-2
    # angle: seam
    project = web.make_web_project(install, tmp_path, monkeypatch)
    style = "web/src/badge.css"
    writer = _admit(project, "test-writer")
    proposed = runner.produce_candidate(writer, "scripted")
    runner.validate_candidate(writer, proposed, "scripted")
    (test,) = proposed.proposals
    assert test.filename.startswith("web/__tests__/") and test.filename.endswith(".test.ts")
    assert all(name in test.data for name in _answers.TEST_NAMES[:2])

    sup._put(project.workspace / test.filename, test.data)
    coder = _admit(project, "frontend-coder", supplied_tests=[test.filename],
                   targets=[web.SOURCE, style])
    answered = runner.produce_candidate(coder, "scripted")
    runner.validate_candidate(coder, answered, "scripted")
    texts = {item.filename: item.data for item in answered.proposals}
    assert texts[web.SOURCE].startswith(web.BEFORE + "// ")
    assert texts[style].startswith("/* ") and texts[style].endswith(" */\n")


@pytest.mark.parametrize("name, text", [
    ("web/__tests__/helpers.ts", "export const a = 1;\n"),
    ("web/__tests__/a.json", "{}\n"),
    ("unit_tests/test_a.py", "def test_a():\n    pass\n")],
    ids=["no test", "json", "python"])
def test_frontend_coder_needs_a_supplied_vitest_test(
        install, tmp_path, monkeypatch, name, text):
    # covers: BO-3500e-2
    # angle: discrimination
    project = web.make_web_project(install, tmp_path, monkeypatch)
    sup._put(project.workspace / name, text)
    with pytest.raises(AdmissionError):
        _admit(project, "frontend-coder", supplied_tests=[name])
    sup._put(project.workspace / web.SPEC, web.spec())
    if name.endswith(".ts"):
        _admit(project, "frontend-coder", supplied_tests=[name, web.SPEC])


def test_a_record_without_an_agent_stays_with_the_python_pair(install, tmp_path):
    # covers: BO-3500e-2
    # angle: boundary
    project = sup.make_project(install, tmp_path, changes={"assigned_agent": None})
    admitted = _admit(project, "test-writer", targets=[_answers.SOURCE_PATH])
    assert admitted.detail.producer == "python-coder"
    with pytest.raises(AdmissionError, match="python-coder"):
        _admit(project, "test-writer", targets=[web.SOURCE])


@pytest.mark.parametrize("path, before, after, changed", [
    ("web/a.ts", "x = 1\n", "x  =  1\n", True), ("web/a.css", "a{}\n", "a{}\n", False),
    ("scripts/a.py", "x = 1\n", "x  =  1  # one\n", False),
    ("scripts/a.py", "x = 1\n", "x = 2\n", True)])
def test_a_web_draft_is_compared_as_text(tmp_path, path, before, after, changed):
    # covers: BO-3500e-2
    # angle: discrimination
    sup._put(tmp_path / path, before)
    sup.git(tmp_path, "init", "-q")
    sup.git(tmp_path, "add", "-A")
    sup.git(tmp_path, "-c", "user.name=a", "-c", "user.email=a@example.invalid", "commit",
            "-q", "-m", "a")
    sup._put(tmp_path / path, after)
    state = {"workspace": str(tmp_path), "test_files": [], "changed_files": [path]}
    assert gate_steps._more_than_comments(state) is changed
