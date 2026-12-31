"""DK-900b-1-iv: a test writer asked again is given its earlier test files and repairs them."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

RED_GATE = "gate_red_gate"
GOOD = _answers.test_file("red")
BROKEN = GOOD.replace('"scripts/x.py"', '"missing/x.py"')
HELPER_PATH = "unit_tests/test_helper_x.py"
#: A second test file of the draft: CRLF line breaks and none after the last line.
HELPER = (f'''"""Helper tests of {_answers.AC_ID}."""\n\n\ndef test_helper():\n    assert True'''
          ).replace("\n", "\r\n")
MARK_ONE = "# marker_alpha_111\n"
MARK_TWO = "# marker_beta_222\n"
_RUNS: dict[str, tuple[Any, Any]] = {}


def _wrap(patch, drafts):
    """Replace the n-th draft of the test writer by a list of (path, text); None keeps it."""
    from kernel.standalone_agent.families import build_authors

    real = build_authors.scripted
    count = {"tests": 0}

    def author(profile, case):
        payload, files, usage = real(profile, case)
        if profile.writes == "new-tests":
            index = count["tests"]
            count["tests"] += 1
            if index < len(drafts) and drafts[index] is not None:
                made = type(files[0])
                files = [made(name, text) for name, text in drafts[index]]
                payload = {**payload, "tests": [name for name, _ in drafts[index]]}
        return payload, files, usage

    patch.setattr(build_authors, "scripted", author)


def _built(key, install, factory, drafts):
    """Build one run once per module; each run takes minutes."""
    if key not in _RUNS:
        with pytest.MonkeyPatch.context() as patch:
            patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
            project = sup.make_project(install, factory.mktemp(key))
            sup.scenario(project, patch)
            _wrap(patch, drafts)
            outcome = sup.start(project)
        _RUNS[key] = (project, outcome)
    return _RUNS[key]


def _green_run(install, factory):
    return _built("green", install, factory, [[(_answers.TEST_PATH, BROKEN)]])


def _writers(project) -> list[dict]:
    return [c for c in project.calls if c["role"] == "test-writer"]


def _section(goal: str) -> str:
    """What the goal gives under previous_tests, up to the next section."""
    assert "## previous_tests\n" in goal
    return goal.split("## previous_tests\n", 1)[1].split("\n\n## ", 1)[0]


def _given(goal: str) -> str:
    """The files of the section: all after the request."""
    return _section(goal).partition("\n")[2]


def test_a_redraft_after_the_green_check_gets_the_earlier_test_text(install, tmp_path_factory):
    # covers: DK-900b-1-iv
    # angle: discrimination
    assert BROKEN != GOOD and BROKEN.count("\n") > 5
    project, _ = _green_run(install, tmp_path_factory)
    writers = _writers(project)

    assert len(writers) >= 2, project.record().failure
    goal = writers[1]["goal"]
    assert "failing_tests" in goal
    assert "## previous_tests" in goal
    header = "### " + _answers.TEST_PATH
    assert header in goal
    assert BROKEN in goal
    assert goal.index("## previous_tests") < goal.index(header) < goal.index(BROKEN)


def test_every_file_of_the_draft_is_given(install, tmp_path_factory):
    # covers: DK-900b-1-iv
    # angle: boundary
    project, _ = _built("two", install, tmp_path_factory, [
        [(_answers.TEST_PATH, BROKEN), (HELPER_PATH, HELPER)]])
    writers = _writers(project)

    assert len(writers) >= 2, project.record().failure
    assert _given(writers[1]["goal"]) == "\n".join(
        ["### " + HELPER_PATH, HELPER, "### " + _answers.TEST_PATH, BROKEN])


def test_the_writer_is_asked_to_repair_and_to_give_every_file_again(install, tmp_path_factory):
    # covers: DK-900b-1-iv
    # angle: criterion
    project, _ = _green_run(install, tmp_path_factory)
    writers = _writers(project)

    assert len(writers) >= 2, project.record().failure
    intro = _section(writers[1]["goal"]).partition("\n")[0].casefold()
    assert "repair" in intro
    assert "every file" in intro
    assert "leave" in intro


def test_a_refused_red_check_and_a_chosen_redraft_give_the_latest_draft(
        install, tmp_path_factory):
    # covers: DK-900b-1-iv
    # angle: discrimination
    first = _answers.test_file("green") + MARK_ONE
    second = _answers.test_file("green") + MARK_TWO
    project, outcome = _built("refused", install, tmp_path_factory, [
        [(_answers.TEST_PATH, first)],
        [(_answers.TEST_PATH, second), (HELPER_PATH, HELPER)]])

    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.gate_id == RED_GATE
    writers = _writers(project)
    assert len(writers) == 2
    assert MARK_ONE in _given(writers[1]["goal"])
    drafts = project.log_root / "runs" / sup.RUN_ID / "drafts" / "write_failing_tests"
    (drafts / "attempt-2" / f"{HELPER_PATH}.draft").unlink()  # a draft that is gone is left out

    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
        sup._put(project.install / "config" / "knowledge_sink.json",
                 json.dumps({"operational_log_root": str(project.log_root)}))
        sup.scenario(project, patch)
        sup.graph().resume_build_run(
            sup.RUN_ID, {"gate_id": RED_GATE, "action": "redraft"},
            install_root=project.install)

    writers = _writers(project)
    assert len(writers) == 3, project.record().failure
    assert _given(writers[2]["goal"]) == f"### {_answers.TEST_PATH}\n{second}"
    assert MARK_ONE not in writers[2]["goal"]


def test_the_first_draft_is_given_no_earlier_files(install, tmp_path_factory):
    # covers: DK-900b-1-iv
    # angle: boundary
    project, _ = _green_run(install, tmp_path_factory)

    assert project.calls[0]["role"] == "test-writer"
    assert "previous_tests" not in project.calls[0]["goal"]


def test_the_earlier_tests_reach_the_writer_from_start_build_run(install, tmp_path_factory):
    # covers: DK-900b-1-iv
    # angle: reachability
    project, _ = _green_run(install, tmp_path_factory)
    writes = [s for s in project.steps()
              if s.node_id == "write_failing_tests" and s.node_kind == "model"]

    assert len(writes) == 2
    assert "previous_tests" not in writes[0].state_keys_read
    assert "previous_tests" in writes[1].state_keys_read


def test_a_continued_run_and_a_repeated_ask_get_the_same_files(project, monkeypatch):
    # covers: DK-900b-1-iv
    # angle: failure
    """The second draft stops, the run is continued and its answer is damaged once."""
    from kernel.standalone_agent.errors import ProviderUnavailableError, fail_output_rejected
    from kernel.standalone_agent.families import build_authors

    sup.scenario(project, monkeypatch)
    _wrap(monkeypatch, [[(_answers.TEST_PATH, BROKEN)]])
    wrapped, asked = build_authors.scripted, []

    def author(profile, case):
        if profile.writes == "new-tests":
            asked.append(True)
            if len(asked) == 2:
                message = "the provider is away"
                raise ProviderUnavailableError(message)
            if len(asked) == 3:
                fail_output_rejected("the answer cannot be read", damaged_json="cut off")
        return wrapped(profile, case)

    monkeypatch.setattr(build_authors, "scripted", author)
    assert sup.start(project).status == "failed"
    assert not (project.workspace / _answers.TEST_PATH).exists()

    outcome = sup.graph().continue_build_run(sup.RUN_ID, install_root=project.install)

    assert outcome.status == "waiting_host", project.record().failure
    goals = [call["goal"] for call in _writers(project)]
    assert len(goals) == 4
    assert "## refused_answer" in goals[3]
    for goal in goals[1:]:
        assert _given(goal) == f"### {_answers.TEST_PATH}\n{BROKEN}"
