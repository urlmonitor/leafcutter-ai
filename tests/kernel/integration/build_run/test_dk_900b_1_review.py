"""DK-900b-1: the gates and ends an independent review found wanting on a real requirement."""

from __future__ import annotations

from collections.abc import Callable
import json

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

GREEN_GATE, WRONG_GATE = "gate_green_gate", "gate_wrong_version_check"
CHOICES = ("cancel", "redraft", "retry")
PR = 301


def _roles(project: sup.Project) -> list[str]:
    return [call["role"] for call in project.calls]


def _answer(project: sup.Project, gate_id: str, action: str):
    return sup.graph().resume_build_run(
        sup.RUN_ID, {"gate_id": gate_id, "action": action}, install_root=project.install)


def _continue(project: sup.Project):
    return sup.graph().continue_build_run(sup.RUN_ID, install_root=project.install)


def _on_script(patch: pytest.MonkeyPatch, name: str, *, before: Callable | None = None,
               after: Callable | None = None, instead: Callable | None = None) -> list:
    """Act around the run's calls of one shared script, once; return every argument list."""
    from kernel.graphs.build_run import scripts

    real, wanted = scripts.call, getattr(scripts, name)
    seen: list[list[str]] = []
    done: list[bool] = []

    def call(env, node, script, arguments, **options):
        if script != wanted:
            return real(env, node, script, arguments, **options)
        seen.append(list(arguments))
        first = not done
        done.append(True)
        if first and before:
            before()
        answer = instead() if first and instead else real(env, node, script, arguments, **options)
        if first and after:
            after()
        return answer

    patch.setattr(scripts, "call", call)
    return seen


def _wrong_coder(patch: pytest.MonkeyPatch, drafts: int) -> None:
    """The coder's first ``drafts`` drafts leave the code as wrong as it was."""
    from kernel.standalone_agent.families import build_authors

    real = build_authors.scripted
    made: list[bool] = []

    def author(profile, case):
        payload, files, usage = real(profile, case)
        if profile.writes != "new-tests":
            made.append(True)
            if len(made) <= drafts:
                files = [type(files[0])(files[0].filename, f"# {_answers.AC_ID} draft {len(made)}\n"
                                        + _answers.BEFORE)]
        return payload, files, usage

    patch.setattr(build_authors, "scripted", author)


def _surviving_versions(patch: pytest.MonkeyPatch, replies: int) -> None:
    """The first ``replies`` preparer replies hold a wrong version no test catches."""
    from kernel.standalone_agent import graph_node

    real = graph_node.run_assignment
    made: list[bool] = []

    def watched(assignment, **parameters):
        invocation, result = real(assignment, **parameters)
        if assignment["role"] == "test-breaker":
            made.append(True)
            if len(made) <= replies:
                reply = json.loads(json.dumps(result.output_payload))
                for entry in reply["entries"]:
                    if entry["name"] == _answers.STOCKED:
                        old = entry["replacements"][0]["old"]
                        entry["replacements"][0]["new"] = old.replace("out-of-stock", "gone")
                result = result.model_copy(update={"output_payload": reply})
        return invocation, result

    patch.setattr(graph_node, "run_assignment", watched)


def test_a_run_root_inside_the_workspace_passes_the_red_gate(project, monkeypatch):
    # covers: DK-900b-1
    # angle: real_artifact
    """The default install keeps its runs in <workspace>/debugging/logs."""
    ignore = project.workspace / ".gitignore"
    ignore.write_text(ignore.read_text(encoding="utf-8") + "debugging/\n",
                      encoding="utf-8", newline="\n")
    sup.git(project.workspace, "commit", "-q", "-am", "ignore the logs")
    sup.git(project.workspace, "update-ref", "refs/remotes/origin/main", "HEAD")
    project.log_root = project.workspace / "debugging" / "logs"
    project.log_root.mkdir(parents=True)
    (project.install / "config" / "knowledge_sink.json").write_text(
        json.dumps({"operational_log_root": str(project.log_root)}), encoding="utf-8")
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project)

    assert outcome.status == "waiting_host", project.record().failure


def test_a_failed_green_gate_redrafts_the_code_once_with_the_gates_answer(
        project, monkeypatch):
    # covers: DK-900b-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    _wrong_coder(monkeypatch, 1)

    assert sup.start(project).status == "waiting_host", project.record().failure

    assert _roles(project) == ["test-writer", "python-coder", "python-coder", "pr-reviewer",
                               "test-breaker"]
    assert "failing_tests" not in project.calls[1]["goal"]
    assert "failing_tests" in project.calls[2]["goal"]


def test_a_second_failed_green_gate_asks_and_a_redraft_continues(project, monkeypatch):
    # covers: DK-900b-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    _wrong_coder(monkeypatch, 2)

    waiting = sup.start(project)

    assert waiting.status == "waiting_human", project.record().failure
    assert (waiting.gate.gate_id, tuple(sorted(waiting.gate.choices))) == (GREEN_GATE, CHOICES)
    assert project.requirement()["work_status"] == "in_progress"

    again = _answer(project, GREEN_GATE, "retry")

    assert (again.status, again.gate.gate_id) == ("waiting_human", GREEN_GATE)
    assert _roles(project).count("python-coder") == 2, "a retry calls no model"

    assert _answer(project, GREEN_GATE, "redraft").status == "waiting_host"

    assert _roles(project).count("python-coder") == 3
    assert project.requirement()["work_status"] == "done"


@pytest.mark.parametrize("gate, spoil", [
    (GREEN_GATE, _wrong_coder), (WRONG_GATE, _surviving_versions)])
def test_cancelling_at_a_later_gate_releases_the_claim(project, monkeypatch, gate, spoil):
    # covers: DK-900b-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    spoil(monkeypatch, 99)
    record = (project.workspace / _answers.RECORD_PATH).read_bytes()
    waiting = sup.start(project)
    assert waiting.status == "waiting_human", project.record().failure
    assert waiting.gate.gate_id == gate

    assert _answer(project, gate, "cancel").status == "cancelled"

    assert (project.workspace / _answers.RECORD_PATH).read_bytes() == record
    assert (project.workspace / _answers.SOURCE_PATH).read_text(
        encoding="utf-8") == _answers.BEFORE
    assert not (project.workspace / _answers.TEST_PATH).exists()


def test_a_surviving_wrong_version_redrafts_the_code_once_and_then_asks(
        project, monkeypatch):
    # covers: DK-900b-1
    # angle: failure
    """The survivor stays pinned to the work, so it is replayed and not bought again."""
    sup.scenario(project, monkeypatch)
    _surviving_versions(monkeypatch, 99)

    waiting = sup.start(project)

    assert waiting.status == "waiting_human", project.record().failure
    assert waiting.gate.gate_id == WRONG_GATE
    roles = _roles(project)  # DK-900b-1-vii: the tests go back three times, the coder is not asked
    assert [roles.count(role) for role in ("test-writer", "python-coder", "test-breaker")] == [
        4, 1, 1]
    assert "survivors" in [c for c in project.calls if c["role"] == "test-writer"][1]["goal"]


def test_a_commit_a_person_makes_during_the_catch_up_is_not_pushed(project, monkeypatch):
    # covers: DK-900b-1
    # angle: boundary
    sup.scenario(project, monkeypatch)
    _on_script(monkeypatch, "SYNC", after=lambda: sup.git(
        project.workspace, "commit", "-q", "--allow-empty", "-m", "mine"))

    assert sup.start(project).status == "failed"

    assert project.record().failure.code == "head_moved"
    assert project.step_calls("open_pr") == []


def test_the_review_step_is_given_the_one_commit_it_may_push(project, monkeypatch):
    # covers: DK-900b-1
    # angle: boundary
    sup.scenario(project, monkeypatch)
    ours: list[str] = []

    def commit_of_a_person() -> None:
        ours.append(project.head())
        sup.git(project.workspace, "commit", "-q", "--allow-empty", "-m", "mine")

    seen = _on_script(monkeypatch, "OPEN_PR", before=commit_of_a_person)

    sup.start(project)

    assert "--expect-head" in seen[0], seen
    assert seen[0][seen[0].index("--expect-head") + 1] == ours[0]


def test_an_unrelated_stop_does_not_pay_the_preparer_again(project, monkeypatch):
    # covers: DK-900b-1
    # angle: failure
    from kernel.graphs.runtime import CodeStepAnswer

    sup.scenario(project, monkeypatch)
    _on_script(monkeypatch, "WV_RUNNER",
               instead=lambda: CodeStepAnswer(1, None, "", "the disk said no"))
    assert sup.start(project).status == "failed"
    assert project.record().failure.code == "wrong_version_recover_failed"

    assert _continue(project).status == "waiting_host", project.record().failure

    assert _roles(project).count("test-breaker") == 1


def _event(**fields) -> dict:
    return {**sup.checks(_answers.TOTAL_CHECKS), **fields}


def _resume(project: sup.Project, event: dict):
    sup.tell_github(project, event)
    return sup.graph().resume_build_run(sup.RUN_ID, event, install_root=project.install)


@pytest.mark.parametrize("event", [
    _event(merged=True, pr_number=999), _event(merged=True), _event(pr_number=999)])
def test_a_notification_of_another_pull_request_is_refused(project, monkeypatch, event):
    # covers: DK-900b-1
    # angle: boundary
    sup.scenario(project, monkeypatch)
    sup.start(project)

    with pytest.raises(ValueError, match="301"):
        _resume(project, event)

    assert project.record().status.value == "waiting_host"


def test_a_closed_unmerged_pull_request_ends_the_run_as_failed(project, monkeypatch):
    # covers: DK-900b-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    sup.start(project)

    outcome = _resume(project, _event(closed=True, pr_number=PR))

    assert outcome.status == "failed"
    failure = project.record().failure
    assert (failure.code, failure.restartable) == ("pull_request_closed", False)


def test_the_catch_up_merge_is_recognised_without_origin_head(project):
    # covers: DK-900b-1
    # angle: boundary
    from kernel.graphs.build_run import delivery_steps

    ws = project.workspace
    mine = project.head()
    sup.git(ws, "checkout", "-q", "-b", "main-moved")
    sup.git(ws, "commit", "-q", "--allow-empty", "-m", "theirs")
    sup.git(ws, "update-ref", "refs/remotes/origin/main", "HEAD")
    sup.git(ws, "checkout", "-q", _answers.BRANCH)
    sup.git(ws, "commit", "-q", "--allow-empty", "-m", "built")
    mine = project.head()
    sup.git(ws, "merge", "-q", "--no-ff", "--no-edit", "origin/main")
    sup.git(ws, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")

    assert delivery_steps._merged_by_catch_up(ws, mine)


def test_the_usage_of_a_rejected_model_call_is_counted(project, monkeypatch):
    # covers: DK-900b-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    from kernel.standalone_agent.families import build_authors

    real = build_authors.scripted

    def rejected(profile, case):
        payload, files, usage = real(profile, case)
        if profile.writes != "new-tests":
            payload = {**payload, "files": ["scripts/unlisted.py"]}
            usage = usage.model_copy(update={"input_tokens": 4242, "calls": 1})
        return payload, files, usage

    monkeypatch.setattr(build_authors, "scripted", rejected)

    outcome = sup.start(project)

    assert project.record().failure.code == "output_rejected"
    assert (outcome.usage_total["input_tokens"], outcome.usage_total["calls"]) == (
        _answers.distinct_usage(1)["input_tokens"] + 4242, 2)


def test_a_stop_after_the_done_mark_does_not_call_the_requirement_claimed(
        project, monkeypatch):
    # covers: DK-900b-1
    # angle: failure
    from kernel.graphs.runtime import CodeStepAnswer

    sup.scenario(project, monkeypatch)
    _on_script(monkeypatch, "COMMIT", instead=lambda: CodeStepAnswer(1, None, "", "no"))

    assert sup.start(project).status == "failed"

    remedy = project.record().failure.remedy
    assert "stays claimed" not in remedy and "marked done" in remedy, remedy


def test_the_pull_request_claims_no_wrong_version_run_when_none_applied(
        install, tmp_path, monkeypatch):
    # covers: DK-900b-1
    # angle: boundary
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    specs = [{**{key: value for key, value in spec.items() if key != "must_catch"},
              "angle": "criterion"}  # "discrimination" alone would run the fix undone
             for spec in _answers.RECORD["test_spec"]]
    project = sup.make_project(install, tmp_path, changes={"test_spec": specs})
    sup.scenario(project, monkeypatch)

    assert sup.start(project).status == "waiting_host", project.record().failure

    body = (project.log_root / "runs" / sup.RUN_ID / "work" / "pr-body.md").read_text(
        encoding="utf-8")
    assert "wrong-version runs passed" not in body and "no wrong version" in body, body
    assert "test-breaker" not in _roles(project)
