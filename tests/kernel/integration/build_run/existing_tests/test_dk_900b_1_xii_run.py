"""
MODULE: tests.kernel.integration.build_run.existing_tests.test_dk_900b_1_xii_run
GOAL: A build run runs the existing tests that use its changed code and names the broken ones.
BUSINESS CONTEXT: DK-900b-1-xii.
"""

# criterion: DK-900b-1-xii
from __future__ import annotations

import importlib
import json
import re
from types import SimpleNamespace

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

EXISTING = "scripts/build_orchestration/existing_tests.py"
HEAD = (
    "import sys\nfrom pathlib import Path\n\n"
    "sys.path.insert(0, str(Path(__file__).resolve().parents[1] / \"scripts\"))\n"
    "from x import availability\n\n\n")
BADGE = "unit_tests/test_old_badge.py"
RED = "unit_tests/test_old_red.py"


def _module():
    try:
        return importlib.import_module("kernel.graphs.build_run.existing_test_runs")
    except ImportError:
        raise AssertionError(
            "the package kernel.graphs.build_run.existing_test_runs is not there yet") from None


def _commit(project, files):
    for rel, text in files.items():
        path = project.workspace / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    sup.git(project.workspace, "add", "-A")
    sup.git(project.workspace, "commit", "-q", "-m", "old tests")
    sup.git(project.workspace, "update-ref", "refs/remotes/origin/main", "HEAD")


OLD_FILES = {
    BADGE: HEAD + "def test_old_badge():\n    assert availability(0) == \"in-stock\"\n",
    RED: HEAD + "def test_old_red():\n    assert availability(5) == \"sold\"\n",
}


@pytest.fixture
def old_tests(project):
    _commit(project, OLD_FILES)
    return project


@pytest.fixture
def light(tmp_path):
    """A small committed repository without the deployed install: for tests that fake the script."""
    root = tmp_path / "repo"
    root.mkdir()
    sup.git(root, "init", "-q", "-b", "main")
    for key, value in (("user.email", "build@example.invalid"), ("user.name", "Build"),
                       ("core.autocrlf", "false"), ("core.hooksPath", "no-hooks")):
        sup.git(root, "config", key, value)
    made = SimpleNamespace(workspace=root, install=tmp_path)
    _commit(made, {_answers.SOURCE_PATH: _answers.BEFORE, **OLD_FILES})
    return made


def _env(project, tmp_path):
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    return SimpleNamespace(install_root=project.install, run_id=sup.RUN_ID,
                           run_dir=tmp_path / "run", work=lambda name: work / name,
                           store=None)


def _fake_call(monkeypatch, answers, record):
    from kernel.graphs import runtime
    from kernel.graphs.build_run import scripts

    real = scripts.call

    def call(env, node, script, arguments, **kw):
        if script != EXISTING:
            return real(env, node, script, arguments, **kw)
        record.append({"arguments": list(arguments), "stdin": kw.get("stdin") or ""})
        answer = answers[min(len(record) - 1, len(answers) - 1)]
        return runtime.CodeStepAnswer(0, answer, json.dumps(answer), "")

    monkeypatch.setattr(scripts, "call", call)


def _write_draft(project, extra=""):
    path = project.workspace / _answers.SOURCE_PATH
    path.write_text(_answers.AFTER + extra, encoding="utf-8", newline="\n")


def _names(stdin):
    return set(re.findall(r"test_\w+\.py", stdin))


def _paths(result):
    return [item if isinstance(item, str) else item[0] for item in result]


def _text(lines):
    return lines if isinstance(lines, str) else "\n".join(lines)


def _pr_body(project):
    found = list(project.log_root.rglob("pr-body.md"))
    assert found
    return found[-1].read_text(encoding="utf-8")


def _status(outcome):
    return str(getattr(outcome.status, "value", outcome.status))


def test_a_broken_existing_test_is_named_in_the_pull_request(old_tests, monkeypatch):
    # covers: DK-900b-1-xii
    # angle: reachability
    """AC DK-900b-1-xii: a broken existing test is named with its error in the pull request."""
    sup.scenario(old_tests, monkeypatch)
    outcome = sup.start(old_tests)
    assert _status(outcome) == "waiting_host"
    found = (old_tests.step("green_gate").output or {}).get("existing_tests")
    assert found is not None, "the green gate recorded no existing_tests answer"
    assert found["files"] == 2
    assert len(found["failing_tests"]) == 1 and "test_old_badge" in found["failing_tests"][0]
    assert len(found["failed_before"]) == 1 and "test_old_red" in found["failed_before"][0]
    assert [call["role"] for call in old_tests.calls] == list(_answers.ROLES)
    body = _pr_body(old_tests)
    prefix = "Fails since this change: "
    assert prefix in body
    after = body.split(prefix, 1)[1]
    assert "test_old_badge" in after and "assert" in after.lower()
    assert "1 failed already before it" in body


def test_a_check_that_does_not_run_is_named_and_the_run_goes_on(old_tests, monkeypatch):
    # covers: DK-900b-1-xii
    # angle: failure
    """AC DK-900b-1-xii: existing tests that cannot be run never stop the run."""
    from kernel.graphs.build_run import scripts

    real = scripts.call

    def call(env, node, script, arguments, **kw):
        if script == EXISTING:
            arguments = [*arguments, "--no-such-option"]
        return real(env, node, script, arguments, **kw)

    sup.scenario(old_tests, monkeypatch)
    monkeypatch.setattr(scripts, "call", call)
    outcome = sup.start(old_tests)
    assert _status(outcome) == "waiting_host"
    assert "Existing tests that use the changed code: not run, " in _pr_body(old_tests)


def test_the_same_draft_is_looked_at_once(light, monkeypatch, tmp_path):
    # covers: DK-900b-1-xii
    # angle: discrimination
    """AC DK-900b-1-xii: the same draft is not tested twice; another draft is."""
    existing = _module()
    record = []
    _fake_call(monkeypatch, [{"files": 2, "failing_tests": [], "seconds": 1}], record)
    env = _env(light, tmp_path)
    _write_draft(light)
    existing.observe(env, light.workspace, [_answers.SOURCE_PATH])
    existing.observe(env, light.workspace, [_answers.SOURCE_PATH])
    _write_draft(light, "\n")
    existing.observe(env, light.workspace, [_answers.SOURCE_PATH])
    assert len(record) == 2
    for call in record:
        assert _names(call["stdin"]) == {"test_old_badge.py", "test_old_red.py"}


def test_the_time_of_all_drafts_together_is_limited(light, monkeypatch, tmp_path):
    # covers: DK-900b-1-xii
    # angle: boundary
    """AC DK-900b-1-xii: after half an hour of drafts a further draft is not tested."""
    existing = _module()
    record = []
    _fake_call(monkeypatch, [{"files": 2, "failing_tests": [], "seconds": 900}], record)
    env = _env(light, tmp_path)
    results = []
    for extra in ("", "\n", "\n\n"):
        _write_draft(light, extra)
        results.append(existing.observe(env, light.workspace, [_answers.SOURCE_PATH]))
    assert len(record) == 2
    for call in record:
        arguments = call["arguments"]
        assert arguments[arguments.index("--limit-seconds") + 1] == "600"
    assert "used up" in results[2]["error"]


def test_tests_that_name_what_was_changed_come_first(light):
    # covers: DK-900b-1-xii
    # angle: discrimination
    """AC DK-900b-1-xii: tests naming what the change took away are ranked first."""
    from kernel.graphs.build_run.file_choice import git_read, snapshot

    existing = _module()
    top = git_read.top_folder(light.workspace)
    reader = git_read.BlobReader(top)
    try:
        snap = snapshot.load_snapshot(light.workspace, "HEAD", reader)
        far_red = {BADGE: 0, RED: 1}
        assert _paths(existing.ranked(snap, far_red, ['return "sold"']))[0] == RED
        level = {BADGE: 0, RED: 0}
        assert _paths(existing.ranked(snap, level, ['return "in-stock"']))[0] == BADGE
        near_red = {BADGE: 1, RED: 0}
        assert _paths(existing.ranked(snap, near_red, []))[0] == RED
        assert _paths(existing.ranked(snap, near_red, ["availability"]))[0] == RED
    finally:
        close = getattr(reader, "close", None)
        if close:
            close()


def test_far_tests_are_left_out_and_helpers_are_no_step():
    # covers: DK-900b-1-xii
    # angle: boundary
    """AC DK-900b-1-xii: at most two product files in between; helpers are no step."""
    importers = {
        "pkg/a.py": {"tests/test_a.py", "tests/_help1.py", "pkg/b.py"},
        "tests/_help1.py": {"tests/test_h.py", "tests/_help2.py"},
        "tests/_help2.py": {"tests/test_h2.py"},
        "pkg/b.py": {"tests/test_b.py", "pkg/c.py"},
        "pkg/c.py": {"tests/test_c.py"},
    }
    existing = _module()
    zero = dict(existing.using(importers, ["pkg/a.py"], 0))
    assert zero == {"tests/test_a.py": 0, "tests/test_h.py": 0, "tests/test_h2.py": 0}
    one = dict(existing.using(importers, ["pkg/a.py"], 1))
    assert one == {"tests/test_a.py": 0, "tests/test_h.py": 0, "tests/test_h2.py": 0,
                   "tests/test_b.py": 1}
    assert "tests/test_c.py" not in one
    two = dict(existing.using(importers, ["pkg/a.py"], 2))
    assert two.get("tests/test_c.py") == 2


def test_tests_beside_a_broken_one_get_a_second_run(light, monkeypatch, tmp_path):
    # covers: DK-900b-1-xii
    # angle: criterion
    """AC DK-900b-1-xii: tests sharing a helper with a broken one run a second time."""
    existing = _module()
    _commit(light, {
        "unit_tests/_help.py": HEAD + "__all__ = [\"availability\"]\n",
        "unit_tests/test_one.py": "from _help import availability\n\n\n"
                                  "def test_one():\n    assert availability(0)\n",
        "unit_tests/test_two.py": "from _help import availability\n\n\n"
                                  "def test_two():\n    assert availability(0)\n",
    })
    record = []
    first = {"files": 4, "seconds": 1, "failing_tests": ["unit_tests/test_one.py::test_one"],
             "errors": [{"nodeid": "unit_tests/test_one.py::test_one", "error": "AssertionError"}],
             "not_run": [BADGE, RED, "unit_tests/test_two.py"]}
    second = {"files": 1, "seconds": 1, "failing_tests": ["unit_tests/test_two.py::test_two"],
              "errors": [{"nodeid": "unit_tests/test_two.py::test_two", "error": "AssertionError"}],
              "not_run": []}
    _fake_call(monkeypatch, [first, second], record)
    _write_draft(light)
    result = existing.observe(_env(light, tmp_path), light.workspace, [_answers.SOURCE_PATH])
    assert len(record) == 2
    assert _names(record[1]["stdin"]) == {"test_two.py"}
    failing = " ".join(result["failing_tests"])
    assert len(result["failing_tests"]) == 2
    assert "test_one" in failing and "test_two" in failing
    assert sorted(_names(" ".join(result["not_run"]))) == ["test_old_badge.py", "test_old_red.py"]


def test_the_helper_with_the_most_broken_tests_comes_first():
    # covers: DK-900b-1-xii
    # angle: discrimination
    """AC DK-900b-1-xii: first the tests of the helper with the largest broken share."""
    existing = _module()
    m1, m2 = "unit_tests/test_m1.py", "unit_tests/test_m2.py"
    few = [f"unit_tests/test_f{n}.py" for n in range(1, 5)]
    q = "unit_tests/test_q.py"
    importers = {
        "unit_tests/_most.py": {m1, m2},
        "unit_tests/_few.py": set(few),
        "pkg/p.py": {few[0], q},
    }
    left = [few[1], few[2], q, m2]
    result = _paths(existing.beside(importers, [m1, few[0]], left))
    assert result == [m2, few[1], few[2]]


def test_a_long_list_is_cut_and_says_how_many_are_missing():
    # covers: DK-900b-1-xii
    # angle: boundary
    """AC DK-900b-1-xii: a long list is cut at 20 names and says how many more."""
    existing = _module()
    names = [f"unit_tests/test_b{n:02d}.py::test_b{n:02d}" for n in range(25)]
    answer = {"files": 30, "seconds": 1, "failing_tests": names, "failed_before": [],
              "errors": [{"nodeid": name, "error": "AssertionError"} for name in names],
              "not_run": ["unit_tests/test_far.py"]}
    text = _text(existing.in_words(answer))
    assert len(set(re.findall(r"test_b\d\d", text))) == 20
    assert "5 more" in text
    assert "unit_tests/test_far.py" in text


@pytest.mark.parametrize("second", [{"error": "no result: boom"}, None],
                         ids=["without_result", "without_answer"])
def test_a_failed_second_call_keeps_the_first_answer(light, monkeypatch, tmp_path, second):
    # covers: DK-900b-1-xii
    # angle: failure
    """AC DK-900b-1-xii: what the second call did not test stays named as not run."""
    existing = _module()
    _commit(light, {
        "unit_tests/_help.py": HEAD + "__all__ = [\"availability\"]\n",
        "unit_tests/test_one.py": "from _help import availability\n",
        "unit_tests/test_two.py": "from _help import availability\n",
    })
    record = []
    first = {"files": 4, "seconds": 1, "failing_tests": ["unit_tests/test_one.py::test_one"],
             "not_run": [BADGE, RED, "unit_tests/test_two.py"]}
    _fake_call(monkeypatch, [first, second], record)
    _write_draft(light)
    result = existing.observe(_env(light, tmp_path), light.workspace, [_answers.SOURCE_PATH])
    assert len(record) == 2
    assert result["files"] == 4
    assert result["failing_tests"] == ["unit_tests/test_one.py::test_one"]
    assert "unit_tests/test_two.py" in result["not_run"]
    assert "Not run: unit_tests/test_two.py" in _text(existing.in_words(result))


def test_a_file_that_cannot_run_here_is_named():
    # covers: DK-900b-1-xii
    # angle: criterion
    """AC DK-900b-1-xii: the pull request names the files that cannot run on this machine."""
    answer = {"files": 2, "failing_tests": [], "failed_before": [], "not_run": [],
              "skipped": ["unit_tests/test_windows_only.py"]}
    text = _text(_module().in_words(answer))
    assert "Cannot run on this machine: unit_tests/test_windows_only.py" in text
