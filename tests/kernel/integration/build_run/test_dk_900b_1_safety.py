"""DK-900b-1: a person's files survive a build, and a run never claims a success it lacks."""

from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

MINE = "scripts/mine.py"
INDEX = "docs/INDEX.md"


def _clean_project(install: Path, base: Path) -> sup.Project:
    """The contract's project without its uncommitted docs/INDEX.md, which a start refuses."""
    project = sup.make_project(install, base)
    sup.git(project.workspace, "checkout", "-q", "--", INDEX)
    return project


@pytest.fixture
def project(install, tmp_path, monkeypatch) -> sup.Project:
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    return _clean_project(install, tmp_path)


def _during(patch: pytest.MonkeyPatch, role: str, action: Callable[[], None]) -> None:
    """Do what a person would do while the ``role`` specialist works, once."""
    from kernel.standalone_agent import graph_node

    real = graph_node.run_assignment
    done: list[bool] = []

    def watched(assignment, **parameters):
        answered = real(assignment, **parameters)
        if assignment["role"] == role and not done:
            done.append(True)
            action()
        return answered

    patch.setattr(graph_node, "run_assignment", watched)


def _write(project: sup.Project, path: str, text: str) -> Path:
    file = project.workspace / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8", newline="\n")
    return file


def _continue(project: sup.Project):
    return sup.graph().continue_build_run(sup.RUN_ID, install_root=project.install)


def _roles(project: sup.Project) -> list[str]:
    return [call["role"] for call in project.calls]


def _committed(project: sup.Project) -> list[str]:
    return [path for call in project.step_calls("commit_changes") for path in call["paths"]]


@pytest.mark.parametrize("path, code", [
    (_answers.SOURCE_PATH, "relevant_files_changed"),
    (".gitignore", "tracked_changes_present"),
    (INDEX, "tracked_changes_present"),
    (MINE, "untracked_files_present"),
])
def test_a_persons_uncommitted_change_refuses_the_start(project, monkeypatch, path, code):
    # covers: DK-900b-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    mine = _write(project, path, "# my edit\n")

    assert sup.start(project).status == "failed"

    failure = project.record().failure
    assert (failure.code, path in failure.remedy) == (code, True)
    assert project.calls == [] and project.requirement()["work_status"] == "todo"
    assert mine.read_text(encoding="utf-8") == "# my edit\n"


def test_a_branch_with_commits_of_its_own_is_refused(project, monkeypatch):
    # covers: DK-900b-1
    # angle: failure
    """The reviewer would judge them and the pull request would carry them."""
    sup.scenario(project, monkeypatch)
    sup.git(project.workspace, "commit", "-q", "--allow-empty", "-m", "mine")

    assert sup.start(project).status == "failed"

    assert project.record().failure.code == "branch_has_commits"
    assert project.calls == []


def test_the_real_catch_up_step_refuses_a_dirty_index(project):
    # covers: DK-900b-1
    # angle: real_artifact
    """Why the start refuses it: the shared step takes no tracked change, up to date or not."""
    origin = project.workspace.parent / "origin.git"
    sup.git(project.workspace, "clone", "-q", "--bare", str(project.workspace), str(origin))
    sup.git(origin, "symbolic-ref", "HEAD", "refs/heads/main")
    sup.git(origin, "update-ref", "refs/heads/main", project.head())
    sup.git(project.workspace, "remote", "add", "origin", str(origin))
    _write(project, INDEX, "# regenerated\n")
    script = Path(__file__).resolve().parents[4] / "templates" / "scripts" / "sync_with_main.py"

    done = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(script), "--workspace", str(project.workspace)],
        capture_output=True, encoding="utf-8", timeout=300, check=False)

    answer = json.loads(done.stdout)
    assert (answer["status"], answer["reason_code"]) == ("refused", "policy_dirty_tree"), answer


def test_a_file_a_person_adds_during_the_run_stops_it_and_is_never_committed(
        project, monkeypatch):
    # covers: DK-900b-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    _during(monkeypatch, "python-coder", lambda: _write(project, MINE, "# mine\n"))

    assert sup.start(project).status == "failed"

    failure = project.record().failure
    assert (failure.node, failure.code, failure.restartable) == (
        "implement", "foreign_changes", True)
    assert MINE in failure.remedy and "stays claimed" in failure.remedy
    assert project.requirement()["work_status"] == "in_progress"
    assert (project.workspace / MINE).read_text(encoding="utf-8") == "# mine\n"
    assert _committed(project) == []
    assert (project.workspace / _answers.SOURCE_PATH).read_text(
        encoding="utf-8") == _answers.BEFORE, "nothing is applied beside a foreign change"

    (project.workspace / MINE).unlink()
    assert _continue(project).status == "waiting_host"

    assert _roles(project) == list(_answers.ROLES), "no finished model step is paid again"
    assert MINE not in _committed(project)


def test_a_person_editing_a_file_of_the_run_keeps_the_edit(project, monkeypatch):
    # covers: DK-900b-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    _during(monkeypatch, "python-coder",
            lambda: _write(project, _answers.TEST_PATH, "# my own test\n"))

    assert sup.start(project).status == "failed"

    assert project.record().failure.code == "run_files_changed"
    assert (project.workspace / _answers.TEST_PATH).read_text(
        encoding="utf-8") == "# my own test\n"
    assert _committed(project) == []


@pytest.mark.parametrize("move, code", [
    (("checkout", "-q", "-b", "other"), "branch_changed"),
    (("checkout", "-q", "--detach"), "detached_head"),
    (("commit", "-q", "--allow-empty", "-m", "mine"), "head_moved"),
])
def test_a_branch_or_head_moved_during_the_run_stops_before_the_next_write(
        project, monkeypatch, move, code):
    # covers: DK-900b-1
    # angle: boundary
    sup.scenario(project, monkeypatch)
    _during(monkeypatch, "test-writer", lambda: sup.git(project.workspace, *move))

    assert sup.start(project).status == "failed"

    assert project.record().failure.code == code
    assert not (project.workspace / _answers.TEST_PATH).exists()
    assert _roles(project) == ["test-writer"] and _committed(project) == []


class Killed(BaseException):
    """Ends a drive the way a killed process does: nothing gets to record a failure."""


@pytest.mark.parametrize("error, status", [(KeyError, "failed"), (Killed, "running")])
def test_a_crashed_or_killed_run_continues_its_unfinished_step_without_paying_again(
        project, monkeypatch, error, status):
    # covers: DK-900b-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    from kernel.graphs.build_run import delivery_steps

    real = delivery_steps._body

    def broken(env, state):
        raise error("the remote said nothing readable")

    monkeypatch.setattr(delivery_steps, "_body", broken)
    with pytest.raises(error):
        sup.start(project)

    assert project.record().status.value == status
    if status == "failed":
        failure = project.record().failure
        assert failure.node == "push"
        assert "the remote said nothing readable" in failure.remedy
    paid, head = len(project.calls), project.head()

    monkeypatch.setattr(delivery_steps, "_body", real)
    assert _continue(project).status == "waiting_host"

    assert (len(project.calls), project.head()) == (paid, head), "no second commit, no new call"
    assert len(project.step_calls("commit_changes")) == 1


def test_cancelling_at_the_red_gate_removes_only_the_runs_files_and_the_claim(
        project, monkeypatch):
    # covers: DK-900b-1-ii
    # angle: criterion
    sup.scenario(project, monkeypatch, tests="green")
    record = (project.workspace / _answers.RECORD_PATH).read_bytes()
    waiting = sup.start(project)
    mine = _write(project, MINE, "# mine\n")

    outcome = sup.graph().resume_build_run(
        sup.RUN_ID, {"gate_id": waiting.gate.gate_id, "action": "cancel"},
        install_root=project.install)

    assert outcome.status == "cancelled"
    assert not (project.workspace / _answers.TEST_PATH).exists()
    assert (project.workspace / _answers.RECORD_PATH).read_bytes() == record
    assert mine.read_text(encoding="utf-8") == "# mine\n"
    assert not (project.workspace / ".build-runs").exists(), "no draft stays to be scanned"


@pytest.mark.parametrize("verdict, code", [
    ({"verdict_obtained": False, "message": "the diff was empty"}, "review_no_verdict"),
    ({"verdict_obtained": True, "high_findings": ["the stock check is inverted"]},
     "review_findings"),
])
def test_a_review_without_a_clean_verdict_halts_the_run(project, monkeypatch, verdict, code):
    # covers: DK-900b-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    from kernel.standalone_agent import graph_node

    real = graph_node.run_assignment

    def reviewed(assignment, **parameters):
        invocation, result = real(assignment, **parameters)
        if assignment["role"] == "pr-reviewer":
            result = result.model_copy(update={"output_payload": verdict})
        return invocation, result

    monkeypatch.setattr(graph_node, "run_assignment", reviewed)

    assert sup.start(project).status == "failed"

    failure = project.record().failure
    assert (failure.node, failure.code) == ("review", code)
    said = verdict.get("message") or verdict["high_findings"][0]
    assert said in failure.remedy
    assert _committed(project) == [] and project.step_calls("open_pr") == []
    if failure.restartable:
        assert "stays claimed" in failure.remedy
        assert project.requirement()["work_status"] == "in_progress"
    else:
        assert "claim is released" in failure.remedy
        assert project.requirement()["work_status"] == "todo"


@pytest.mark.parametrize("role, code, unusable", [
    ("pr-reviewer", "review_no_verdict", {"verdict_obtained": False, "message": "no diff"}),
    ("test-breaker", "wrong_version_gate_failed",
     {"work_key": _answers.AC_ID, "entries": []}),
])
def test_an_unusable_answer_is_asked_for_again_on_continue(
        project, monkeypatch, role, code, unusable):
    # covers: DK-900b-1
    # angle: failure
    """The specialist is really called again, not answered from the checkpoint."""
    sup.scenario(project, monkeypatch)
    from kernel.standalone_agent import graph_node

    real = graph_node.run_assignment
    spoiled: list[bool] = []

    def once(assignment, **parameters):
        invocation, result = real(assignment, **parameters)
        if assignment["role"] == role and not spoiled:
            spoiled.append(True)
            result = result.model_copy(update={"output_payload": unusable})
        return invocation, result

    monkeypatch.setattr(graph_node, "run_assignment", once)
    assert sup.start(project).status == "failed"
    assert project.record().failure.code == code

    assert _continue(project).status == "waiting_host"

    assert _roles(project).count(role) == 2
    assert project.requirement()["work_status"] == "done"


@pytest.mark.parametrize("point, paid_after", [
    ("model", ["python-coder", "pr-reviewer", "test-breaker"]), ("code", [])])
def test_a_killed_process_continues_its_unfinished_step(
        project, monkeypatch, point, paid_after):
    # covers: DK-900b-1
    # angle: failure
    marker = project.workspace.parent / "reached"
    helper = Path(__file__).with_name("_killed.py")
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(helper),
               str(helper.with_name("_answers.py")), str(project.install), point, str(marker),
               str(project.workspace), sup.RUN_ID, str(project.settings)]
    log = project.workspace.parent / "killed.log"
    with log.open("wb") as out, subprocess.Popen(
            command, stdout=out, stderr=out, cwd=project.workspace.parent) as process:
        ends = time.monotonic() + 600
        while not marker.exists() and process.poll() is None and time.monotonic() < ends:
            time.sleep(0.2)
        reached = marker.exists() and process.poll() is None
        process.kill()
    assert reached, log.read_text(encoding="utf-8", errors="replace")[-4000:]
    assert project.record().status.value == "running", "nothing could record a failure"
    head = project.head()
    sup.scenario(project, monkeypatch)

    assert _continue(project).status == "waiting_host"

    assert _roles(project) == paid_after, "no finished model step is paid again"
    assert len(project.step_calls("commit_changes")) == 1
    assert point == "model" or project.head() == head, "the commit that landed is adopted"
    assert not (project.workspace / ".build-runs").exists()
