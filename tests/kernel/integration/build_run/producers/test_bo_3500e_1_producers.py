"""BO-3500e-1: the build run picks the author from one closed list and refuses by name."""

# criterion id: BO-3500e-1
from __future__ import annotations

from types import SimpleNamespace

import pytest

from kernel.graphs.build_run import author_steps
from kernel.graphs.build_run.request import StageStop
from kernel.standalone_agent import graph_node, runner
from kernel.standalone_agent.errors import AdmissionError, OutputRejectedError
from kernel.standalone_agent.families import build_authors, build_checks, profiles
from kernel.standalone_agent.families.build_case import BuildCase
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

FIVE = {"python-coder", "frontend-coder", "how-to-author", "reference-author",
        "documentation-expert"}
OFF = ("how-to-author", "reference-author", "documentation-expert")


def _refused_untouched(project, outcome, agent_text):
    failure = project.record().failure
    assert (outcome.status, outcome.gate) == ("failed", None)
    assert failure.code == "requirement_not_producible"
    assert agent_text in failure.remedy
    assert project.calls == []
    assert not [step for step in project.steps() if step.model_called]
    assert not (project.workspace / _answers.TEST_PATH).exists()
    return failure


def test_author_files_and_proof_come_from_the_list(install, tmp_path, monkeypatch):
    # covers: BO-3500e-1
    # angle: criterion
    entry = profiles.PRODUCERS["python-coder"]
    assert entry["suffixes"] == (".py",) and entry["proof"] == "tests"

    real = sup.make_project(install, tmp_path / "real")
    sup.scenario(real, monkeypatch)
    assert sup.start(real).status != "failed"

    monkeypatch.setitem(profiles.PRODUCERS["python-coder"], "suffixes", (".txt",))
    patched = sup.make_project(install, tmp_path / "patched")
    sup.scenario(patched, monkeypatch)
    outcome = sup.start(patched)
    _refused_untouched(patched, outcome, _answers.SOURCE_PATH)


@pytest.mark.parametrize("agent", ["sql-coder", None, "llm-expert"])
def test_an_unknown_or_missing_agent_is_refused_by_name_before_any_cost(
        install, tmp_path, monkeypatch, agent):
    # covers: BO-3500e-1
    # angle: discrimination
    project = sup.make_project(install, tmp_path, changes={"assigned_agent": agent})
    sup.scenario(project, monkeypatch)
    before = project.head()
    record = (project.workspace / _answers.RECORD_PATH).read_bytes()

    outcome = sup.start(project)

    failure = _refused_untouched(project, outcome, str(agent))
    assert project.head() == before
    assert (project.workspace / _answers.RECORD_PATH).read_bytes() == record
    assert "producer" in failure.remedy.lower()
    assert "python-coder" in profiles.PRODUCERS


@pytest.mark.parametrize("agent", OFF)
def test_a_producer_not_switched_on_is_refused(install, tmp_path, monkeypatch, agent):
    # covers: BO-3500e-1
    # angle: discrimination
    project = sup.make_project(install, tmp_path, changes={"assigned_agent": agent})
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project)

    failure = _refused_untouched(project, outcome, agent)
    assert "not switched on" in failure.remedy
    assert profiles.PRODUCERS[agent]["enabled"] is False


def test_the_start_takes_the_role_to_check_and_to_ask_from_the_assigned_producer(
        install, tmp_path, monkeypatch):
    # covers: BO-3500e-1
    # angle: reachability
    monkeypatch.setitem(profiles.PRODUCERS["how-to-author"], "enabled", True)
    monkeypatch.setitem(profiles.PRODUCERS["how-to-author"], "suffixes", (".py",))
    changes = {"assigned_agent": "how-to-author"}

    unrunnable = sup.make_project(install, tmp_path / "unrunnable", changes=changes)
    sup.scenario(unrunnable, monkeypatch)
    assert "how-to-author" not in runner.SUPPORTED_ROLES
    assert sup.start(unrunnable).status == "failed"
    failure = unrunnable.record().failure
    assert failure.code == "role_unavailable" and "how-to-author" in failure.remedy
    assert unrunnable.calls == []

    runnable = sup.make_project(install, tmp_path / "runnable", changes=changes)
    sup.scenario(runnable, monkeypatch)
    monkeypatch.setattr(runner, "SUPPORTED_ROLES", (*runner.SUPPORTED_ROLES, "how-to-author"))
    asked, recorded = [], graph_node.run_assignment

    def as_python(assignment, **parameters):
        """No specialist ships for this producer: note who was asked, answer as Python."""
        asked.append(assignment["role"])
        role = assignment["role"].replace("how-to-author", "python-coder")
        return recorded({**assignment, "role": role}, **parameters)

    monkeypatch.setattr(graph_node, "run_assignment", as_python)
    assert sup.start(runnable).status != "failed"
    assert asked[:2] == ["test-writer", "how-to-author"]


def test_the_list_holds_exactly_five_producers():
    # covers: BO-3500e-1
    # angle: criterion
    assert set(profiles.PRODUCERS) == FIVE
    on = {name for name, entry in profiles.PRODUCERS.items() if entry["enabled"] is True}
    assert on == {"python-coder", "frontend-coder"}
    for name in OFF:
        assert profiles.PRODUCERS[name]["enabled"] is False


def test_a_file_the_producer_may_not_write_is_refused(install, tmp_path, monkeypatch):
    # covers: BO-3500e-1
    # angle: discrimination
    declared = [{"path": _answers.SOURCE_PATH, "state": "existing"},
                {"path": "docs/how-to/x.md", "state": "new"}]
    project = sup.make_project(install, tmp_path, changes={"declared_files": declared})
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project)

    failure = _refused_untouched(project, outcome, "docs/how-to/x.md")
    assert _answers.SOURCE_PATH not in failure.remedy
    assert "python-coder" in failure.remedy
    assert profiles.PRODUCERS["python-coder"]["suffixes"] == (".py",)


def _implement(monkeypatch, agent):
    asked = []

    def run(env, state, node, role, keys, assignment, attempt=1):
        asked.append(role)
        return {"files": ["scripts/x.py"]}

    class FakeLedger:
        def __init__(self, *args):
            pass

        def verify(self, node):
            pass

    monkeypatch.setattr(author_steps.models, "run", run)
    monkeypatch.setattr(author_steps, "Ledger", FakeLedger)
    monkeypatch.setattr(author_steps.runtime, "completed_step", lambda *a, **k: None)
    monkeypatch.setattr(author_steps, "_apply", lambda *a, **k: ["scripts/x.py"])
    requirement = {"component": "c", "criteria": "x"}
    if agent is not None:
        requirement["assigned_agent"] = agent
    state = {"workspace": "/w", "ac_id": "BO-3500e-1", "requirement": requirement,
             "test_files": ["unit_tests/test_x.py"], "sources": ["scripts/x.py"],
             "declared": ["scripts/x.py"], "changed_files": []}
    env = SimpleNamespace(run_dir="/r", store=None, run_id="r")
    author_steps.implement(env, state)
    return asked


def test_a_checkpoint_without_the_agent_continues_with_python_coder(monkeypatch):
    # covers: BO-3500e-1
    # angle: boundary
    assert _implement(monkeypatch, None) == ["python-coder"]
    assert _implement(monkeypatch, "python-coder") == ["python-coder"]
    monkeypatch.setitem(profiles.PRODUCERS["python-coder"], "role", "marker-role")
    assert _implement(monkeypatch, None) == ["marker-role"]
    assert _implement(monkeypatch, "python-coder") == ["marker-role"]


@pytest.mark.parametrize("agent", ["", "llm-expert"])
def test_a_saved_agent_off_the_list_does_not_become_python_coder(monkeypatch, agent):
    # covers: BO-3500e-1
    # angle: discrimination
    with pytest.raises(StageStop) as stopped:
        _implement(monkeypatch, agent)
    assert stopped.value.code == "requirement_not_producible"
    assert repr(agent) in stopped.value.remedy


def test_a_python_build_is_reachable_through_the_start(install, tmp_path, monkeypatch):
    # covers: BO-3500e-1
    # angle: reachability
    assert profiles.PRODUCERS["python-coder"]["enabled"] is True
    project = sup.make_project(install, tmp_path)
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project)

    assert outcome.status != "failed"
    roles = [call["role"] for call in project.calls]
    assert roles[:2] == ["test-writer", "python-coder"]


def _admit(project, target):
    """Admit one standalone test-writer assignment on the project's stored record."""
    assignment = {
        "role": "test-writer", "goal": "Propose the tests.", "ac": _answers.AC_ID,
        "component": _answers.COMPONENT, "criteria": _answers.CRITERIA, "targets": [target],
        "supplied_tests": [], "role_policy": {"read_roots": ["."], "write_mode": "proposal-only"},
        "limits": {"reads": 25, "tokens": 40000, "seconds": 180}}
    return runner.admit_assignment(
        assignment, workspace=project.workspace, install_root=project.install,
        output_dir=project.workspace / "results")


@pytest.mark.parametrize("agent, target", [
    ("sql-coder", _answers.SOURCE_PATH), ("llm-expert", _answers.SOURCE_PATH),
    ("reference-author", "docs/reference/x.md"), ("how-to-author", "docs/how-to/x.md")])
def test_admission_refuses_an_agent_that_is_not_a_switched_on_producer(
        install, tmp_path, agent, target):
    # covers: BO-3500e-1
    # angle: discrimination
    project = sup.make_project(install, tmp_path, changes={"assigned_agent": agent})
    with pytest.raises(AdmissionError, match=agent):
        _admit(project, target)


def test_admission_takes_the_producer_from_the_record(install, tmp_path):
    # covers: BO-3500e-1
    # angle: criterion
    project = sup.make_project(install, tmp_path, changes={"assigned_agent": "frontend-coder"})
    assert _admit(project, "web/badge.ts").detail.producer == "frontend-coder"


def test_the_refused_target_text_names_the_producer(install, tmp_path):
    # covers: BO-3500e-1
    # angle: discrimination
    project = sup.make_project(install, tmp_path)
    with pytest.raises(AdmissionError) as refused:
        _admit(project, "docs/how-to/x.md")
    text = str(refused.value)
    assert "docs/how-to/x.md" in text and "python-coder" in text and ".py" in text
    assert "Python source" not in text


def _content(producer, name, text, writes="targets"):
    admitted = SimpleNamespace(
        detail=SimpleNamespace(ac=_answers.AC_ID, producer=producer),
        profile=SimpleNamespace(writes=writes))
    build_checks._check_content(admitted, name, text)


def test_the_parse_rule_follows_the_producer_not_the_file_name():
    # covers: BO-3500e-1
    # angle: discrimination
    text = f"// {_answers.AC_ID}\nconst a = ;\n"
    with pytest.raises(OutputRejectedError, match="not valid Python"):
        _content("python-coder", "web/badge.ts", text)
    _content("frontend-coder", "scripts/badge.py", text)
    proof = f"# {_answers.AC_ID}\ndef test_badge():\n    pass\n"
    _content("python-coder", "unit_tests/test_badge.py", proof, writes="new-tests")
    with pytest.raises(OutputRejectedError, match="vitest"):
        _content("frontend-coder", "unit_tests/test_badge.py", proof, writes="new-tests")


@pytest.mark.parametrize("producer, target, rule", [
    ("python-coder", "web/badge.ts", "Write Python only,"),
    ("frontend-coder", "scripts/badge.py", "Write only .ts, .tsx, .css files,")])
def test_the_write_rule_follows_the_producer_not_the_first_target(producer, target, rule):
    # covers: BO-3500e-1
    # angle: discrimination
    case = BuildCase(ac=_answers.AC_ID, criteria="c", design=[], targets={target: ""},
                     supplied_tests={}, source_hash="h", producer=producer)
    frame, evidence = build_authors.prompt(case, SimpleNamespace(goal="g"), {})
    assert rule in frame
    assert "producer" not in evidence
