"""DK-900b-1-i: a notification of the checks costs no model, and only GitHub decides the end.

One build run is taken to its wait for the checks; every test starts from a saved copy of its
run folder, at the same paths. GitHub is the shared stand-in; its required checks come from the
repository's rules, never from the notification.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.run_feedback import _gh_stand_in as gh

pytestmark = pytest.mark.shared_layout_reader

_WAITING: dict = {}
SIX = sup.REQUIRED
THREE = ("lint", "unit", "build")
#: State keys that hold the output of an earlier step.
EARLIER_OUTPUT = {
    "requirement", "declared", "sources", "test_files", "changed_files", "findings",
    "red_gate_answer", "code_gate_answer", "wrong_version_reply"}


@pytest.fixture
def waiting(install, tmp_path_factory, monkeypatch) -> tuple[sup.Project, gh.GitHub]:
    """A build run that opened pull request 301 and waits for its checks, and its GitHub."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    if install not in _WAITING:
        base = tmp_path_factory.mktemp("merge-watch")
        with pytest.MonkeyPatch.context() as patch:
            project = sup.make_project(install, base)
            sup.scenario(project, patch)
            assert sup.start(project).status == "waiting_host", project.record().failure
        saved = base / "saved-run"
        shutil.copytree(project.log_root, saved)
        _WAITING[install] = project, saved
    project, saved = _WAITING[install]
    shutil.rmtree(project.log_root)
    shutil.copytree(saved, project.log_root)
    (project.install / "config" / "knowledge_sink.json").write_text(
        json.dumps({"operational_log_root": str(project.log_root)}), encoding="utf-8")
    github = gh.install(monkeypatch, project.workspace.parent)
    github.state.with_suffix(".calls").unlink(missing_ok=True)
    return project, github


def _results(names: tuple, done: int) -> dict[str, str]:
    return {name: "success" if index < done else "pending" for index, name in enumerate(names)}


def _show(project: sup.Project, github: gh.GitHub, **shown: Any) -> None:
    sup.tell_github(project, {})  # the origin remote of the workspace
    github.show(**{"head": project.head(), "branch": _answers.BRANCH, "rules": SIX, **shown})


def _send(project: sup.Project, done: int, *, total: int = 6, merged: bool = False) -> Any:
    return sup.graph().resume_build_run(
        sup.RUN_ID, sup.checks(done, total=total, merged=merged), install_root=project.install)


def _watches(project: sup.Project) -> list:
    return [step for step in project.steps() if step.node_id == "watch_merge"]


def test_each_notification_starts_one_model_free_merge_watch_step_without_usage(waiting):
    # covers: DK-900b-1-i
    # angle: criterion
    project, github = waiting
    before = project.nodes()
    usage = sum(len(step.usage) for step in project.steps())

    # The same notification twice (a repeat), then the last one.
    for number, (done, merged) in enumerate(((4, False), (4, False), (6, True)), start=1):
        _show(project, github, checks=_results(SIX, done),
              pr_state="MERGED" if merged else "OPEN")
        read = len(github.calls())

        outcome = _send(project, done, merged=merged)

        assert project.nodes() == [*before, *["watch_merge"] * number]
        step = _watches(project)[-1]
        assert (step.node_kind, step.model_called, step.usage, step.context_tokens) == (
            "code", False, [], 0)
        assert len(github.calls()) > read, "the step did not read the pull request"
        assert outcome.status == ("completed" if merged else "waiting_host")

    assert sum(len(step.usage) for step in project.steps()) == usage


def _refused_or_ignored(project: sup.Project, done: int, *, merged: bool) -> None:
    try:
        _send(project, done, merged=merged)
    except ValueError:
        return


def _completes_and_ignores_late_ones(project: sup.Project, github: gh.GitHub) -> None:
    _show(project, github, checks=_results(SIX, 4))
    assert _send(project, 4).status == "waiting_host"
    _show(project, github, checks=_results(SIX, 6), pr_state="MERGED")
    assert _send(project, 6, merged=True).status == "completed"
    saved = project.log_root / "runs" / sup.RUN_ID / "run.json"
    record, steps = saved.read_bytes(), project.nodes()

    _refused_or_ignored(project, 6, merged=True)  # repeated
    _refused_or_ignored(project, 4, merged=False)  # late and out of date

    assert saved.read_bytes() == record
    assert project.nodes() == steps


def _a_claimed_merge_of_an_open_pull_request(project: sup.Project, github: gh.GitHub) -> None:
    _show(project, github, checks=_results(SIX, 6))

    outcome = _send(project, 6, merged=True)

    assert outcome.status == "waiting_host", "GitHub says the pull request is still open"
    assert project.record().failure is None


def _green_but_not_merged(project: sup.Project, github: gh.GitHub) -> None:
    _show(project, github, checks=_results(SIX, 6))

    outcome = _send(project, 6)

    # Not waiting_host: BO-4600i-1-vii turns this very state into the merge question.
    assert outcome.status in ("waiting_host", "waiting_human")
    assert project.record().failure is None
    assert not [call for call in github.calls() if call[:2] == ["pr", "merge"]]


def _three_required_checks(project: sup.Project, github: gh.GitHub) -> None:
    """Three checks are required (classic protection) and an optional one still runs."""
    checks = {**_results(THREE, 3), "optional-benchmark": "pending"}
    _show(project, github, rules=(), protection=THREE, checks=checks, pr_state="MERGED")

    assert _send(project, 3, total=3, merged=True).status == "completed"


def _merged_with_a_required_check_not_green(project: sup.Project, github: gh.GitHub) -> None:
    """One required check is red and one never reported; a merged pull request still completes
    the run (BO-4600i-1-vii)."""
    checks = {**_results(SIX, 6), "ci-6": "failure"}
    _show(project, github, rules=(*SIX, "license"), checks=checks, pr_state="MERGED")

    assert _send(project, 6, total=7, merged=True).status == "completed"
    assert project.record().failure is None


def _github_cannot_be_read(project: sup.Project, github: gh.GitHub) -> None:
    _show(project, github, unreadable=True)

    assert _send(project, 6, merged=True).status == "waiting_host"
    assert project.record().failure is None

    _show(project, github, checks=_results(SIX, 6), pr_state="MERGED")
    assert _send(project, 6, merged=True).status == "completed"


@pytest.mark.parametrize("scenario", [
    _completes_and_ignores_late_ones, _a_claimed_merge_of_an_open_pull_request,
    _green_but_not_merged, _three_required_checks, _merged_with_a_required_check_not_green,
    _github_cannot_be_read,
], ids=lambda scenario: scenario.__name__.strip("_"))
def test_run_stays_waiting_then_completes_and_a_late_notification_changes_nothing(
        waiting, scenario):
    # covers: DK-900b-1-i
    # angle: discrimination
    scenario(*waiting)


def test_earlier_step_output_is_not_read_again_on_wake_up(waiting, monkeypatch):
    # covers: DK-900b-1-i
    # angle: criterion
    from kernel.persistence.base import StepRun
    from kernel.persistence.run_store import FileRunStore

    project, github = waiting
    read: list[str] = []

    class Watched(StepRun):
        def __getattribute__(self, name: str) -> Any:
            if name == "output":
                node = object.__getattribute__(self, "node_id")
                if node != "watch_merge":
                    read.append(node)
            return super().__getattribute__(name)

    real = FileRunStore.read_step_runs

    def watched(store: Any, run_id: str) -> list:
        return [Watched.model_construct(**dict(step.__dict__)) for step in real(store, run_id)]

    for done, merged in ((4, False), (6, True)):
        _show(project, github, checks=_results(SIX, done),
              pr_state="MERGED" if merged else "OPEN")
        calls = len(project.calls)
        with monkeypatch.context() as patch:
            patch.setattr(FileRunStore, "read_step_runs", watched)
            _send(project, done, merged=merged)

        assert read == [], f"the output of {sorted(set(read))} was read again"
        assert not EARLIER_OUTPUT & set(_watches(project)[-1].state_keys_read)
        assert len(project.calls) == calls, "a wake-up sent a specialist"

    assert project.record().status.value == "completed"


def test_notification_resumes_the_checkpointed_run_in_a_new_process(waiting):
    # covers: DK-900b-1-i
    # angle: reachability
    """The install's kernel, a fresh process per notification, the same run folder."""
    project, _ = waiting

    for done, merged, status in ((4, False, "waiting_host"), (6, True, "completed")):
        answered = sup.drive(project, "red", "resume", sup.RUN_ID,
                             json.dumps(sup.checks(done, merged=merged)))
        assert answered == {"status": status, "gate": None, "roles": []}

    assert len(_watches(project)) == 2
    assert gh.GitHub(Path(project.workspace.parent / "gh-stand-in" / "github.json")).calls(), (
        "the new process did not read the pull request")
