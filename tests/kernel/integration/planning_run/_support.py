"""
MODULE: tests.kernel.integration.planning_run._support
GOAL: A private install, a real temporary git workspace, a recording of every specialist call and
    the drivers of the planning run, shared by the DK-900d-1 tests.
BUSINESS CONTEXT: DK-900d-1. The graph runs the real run_assignment with the scripted provider;
    no test needs a credential, a service or the real run folder.
ARCHITECTURE: Not a test module. The interface the coder must provide:

kernel/graphs/plan_feature.py
    PlanningRequest(text, component, flow: str | None = None, nodes: tuple[str, ...] = ())
    start_planning_run(request, *, install_root: Path, workspace: Path, run_id: str | None = None,
        settings_file: Path | None = None) -> PlanningOutcome
        With a run_id whose record exists (the `run` command writes it first, DK-900e-1) it
        adopts that record; otherwise it creates one. PlanningRequest is built from JSON, so
        list values are accepted where tuples are named.
    resume_planning_run(run_id, decision: Mapping, *, install_root: Path) -> PlanningOutcome
        decision: {"gate_id", "action", "priority" (final gate)}
    read_planning_state(run_id, *, install_root: Path) -> Mapping
        request, component, route, pt_outcome, paused_at_gate, ac_ids, branch, priority
    planning_stages(route: str, classification: Mapping) -> tuple[str, ...]
    PlanningOutcome: run_id, status, gate (PendingGate | None), usage_total (Mapping)
    PendingGate: gate_id, stage, choices, paths (repo-relative), draft_dir, interaction_id
    DecisionRefused(ValueError)

kernel/graphs/runtime.py
    run_usage(run_store, run_id) -> Mapping of summed usage fields

kernel/persistence (base, run_store, memory)
    StepRun(id, node_id, node_kind, model_called, context_tokens, state_keys_read, outcome,
            attempt, usage)
    RunStorePort.append_step_run(run_id, step) -> StepRun; read_step_runs(run_id) -> list[StepRun]
"""

from __future__ import annotations

import importlib
import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.kernel.integration.planning_run import _answers

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
CONSUMER = ROOT / "eval" / "standalone-agent" / "consumer"
RUN_ID = "pf-20261224-0a1f"
BRANCH = "ac/planning-run"
FLOW = "fern-and-fig/customer-buys-a-plant"
NODES = ("detail", "notify")
AC_STORE = "docs/acceptance-criteria"
MOCK_DATA_FILE = "docs/product-truth/mock-data/fern-and-fig/catalog.mock.json"
MODEL_STEPS = ["triage", "classify", "author_mockdata", "author_po", "author_ba", "author_itpo",
               "author_test_design"]
STAGES = ("mockdata", "po", "ba", "itpo", "test_design")
NEW_IDS = {"UXP-1000", "UXP-1000a", "UXP-1000a-1", "UXP-1000a-1-i"}


def graph() -> Any:
    """The planning graph; the one module this lane adds."""
    return importlib.import_module("kernel.graphs.plan_feature")


def git(workspace: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(workspace), *args], capture_output=True,
                          encoding="utf-8", check=False)
    assert done.returncode == 0, (args, done.stderr)
    return done.stdout


def _put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def make_workspace(base: Path) -> Path:
    """A real git repository holding the plant-shop stores, on an authoring branch."""
    workspace = base / "authoring workspace"
    shutil.copytree(CONSUMER, workspace)
    (workspace / "assignment.json").unlink()
    _put(workspace / _answers.SOURCE_FILE, 'def availability(stock):\n    return "in-stock"\n')
    for folder in ("unit_tests", "unit_tests/shop"):
        name = f"{folder}/test_existing.py"
        _put(workspace / name, "def test_existing():\n    assert True\n")
    git(workspace, "init", "-q", "-b", BRANCH)
    for key, value in (("user.email", "planning@example.invalid"), ("user.name", "Planning"),
                       ("core.autocrlf", "false"), ("core.hooksPath", "no-hooks")):
        git(workspace, "config", key, value)
    git(workspace, "add", "-A")
    git(workspace, "commit", "-q", "-m", "stores")
    return workspace


_COPIES: dict[Path, Path] = {}


@pytest.fixture
def install(shared_reference_layout, tmp_path_factory) -> Path:
    """A private copy of the deployed install whose commit step is the recording stand-in.

    One copy per process and layout; the shared layout fixture itself is function-scoped.
    """
    layout = Path(shared_reference_layout)
    if layout not in _COPIES:
        target = tmp_path_factory.mktemp("planning-install") / "consumer" / ".leafcutter"
        shutil.copytree(layout / ".leafcutter", target)
        shutil.copyfile(HERE / "_commit_stand_in.py", target / "scripts" / "commit_changes.py")
        _COPIES[layout] = target
    return _COPIES[layout]


@dataclass
class Project:
    """One test's install, workspace, run root and model-step settings."""

    install: Path
    workspace: Path
    log_root: Path
    settings: Path
    calls: list[dict[str, Any]] = field(default_factory=list)
    """The assignment of every provider call, in order; a refusal before the call adds none."""
    usage: list[dict[str, int]] = field(default_factory=list)
    """The distinct usage attached to each of those calls."""

    def store(self) -> Any:
        from kernel.persistence.run_store import FileRunStore

        return FileRunStore(self.log_root)

    def steps(self, run_id: str = RUN_ID) -> list[Any]:
        return self.store().read_step_runs(run_id)

    def record(self, run_id: str = RUN_ID) -> Any:
        return self.store().get_run(run_id)

    def model_steps(self) -> list[str]:
        return [step.node_id for step in self.steps() if step.model_called]

    def roles(self) -> list[str]:
        return [call["role"] for call in self.calls]

    def commits(self) -> list[dict[str, Any]]:
        log = self.workspace.parent / "commit-calls.jsonl"
        if not log.is_file():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    def head(self) -> str:
        return git(self.workspace, "rev-parse", "HEAD").strip()

    def store_changes(self) -> str:
        """Uncommitted changes of the two stores in the workspace."""
        return git(self.workspace, "status", "--porcelain", "-uall", "--", "docs")

    def records(self) -> dict[str, list[Path]]:
        found: dict[str, list[Path]] = {}
        for path in (self.workspace / AC_STORE).rglob("*.yaml"):
            if path.name != "index.yaml":
                found.setdefault(path.stem, []).append(path)
        return found

    def stored(self, ac_id: str) -> dict[str, Any]:
        (path,) = self.records()[ac_id]
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    def answer_commits_with(self, status: str) -> None:
        _put(self.workspace.parent / "commit-answer.json", json.dumps({
            "answer_version": 1, "status": status, "reason_code": "check_failed",
            "reason": "recorded refusal", "hook_name": "recorded-check", "failing_files": []}))

    def allow(self, **allowances: int) -> None:
        """Rewrite the model-step settings: the scripted provider, plus per-step allowances."""
        _put(self.settings, json.dumps({
            "default": {"provider": "scripted", "model_tier": "tier-under-test"},
            "steps": {step: {"allowance_tokens": value} for step, value in allowances.items()},
        }))


def make_project(install_root: Path, base: Path) -> Project:
    """A workspace and a run root of its own for one test."""
    log_root = base / "durable" / "logs"
    log_root.mkdir(parents=True)
    _put(install_root / "config" / "knowledge_sink.json",
         json.dumps({"operational_log_root": str(log_root)}))
    project = Project(install_root, make_workspace(base), log_root, base / "model-steps.json")
    project.allow()
    return project


@pytest.fixture
def project(install, tmp_path, monkeypatch) -> Project:
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    return make_project(install, tmp_path)


def _distinct_usage(number: int) -> dict[str, int]:
    return {"input_tokens": 1000 * number + 7, "output_tokens": 100 * number + 3,
            "cache_write_tokens": 10 * number, "cache_read_tokens": 20 * number, "calls": 1}


def scenario(project: Project, monkeypatch: Any, **answers: Any) -> None:
    """Record every provider call and set the recorded answers of one scenario.

    A call is counted where a family's author runs, so an attempt refused before it (the
    allowance) is not one. run_assignment stays the real one. Its result gets a distinct usage
    per call, because the scripted provider reports zero for everything and a sum of zeros
    proves nothing.
    """
    graph()
    from kernel.contracts.capability import Usage
    from kernel.standalone_agent import graph_node, providers
    from kernel.standalone_agent.families.planning import family

    real = graph_node.run_assignment
    sending: dict[str, Any] = {}

    def counted(author: Any) -> Any:
        def call(*inputs: Any) -> Any:
            project.calls.append(dict(sending))
            return author(*inputs)

        return call

    def recorded(assignment: dict[str, Any], **parameters: Any) -> Any:
        sending.clear()
        sending.update(json.loads(json.dumps(assignment)))
        invocation, result = real(assignment, **parameters)
        project.usage.append(_distinct_usage(len(project.calls)))
        usage = Usage.model_validate({"provider": "host", **project.usage[-1]})
        return invocation, result.model_copy(update={"usage": [usage]})

    monkeypatch.setattr(graph_node, "run_assignment", recorded)
    for name, author in list(providers._FAMILIES.items()):
        monkeypatch.setitem(providers._FAMILIES, name, counted(author))
    for name, stage in _answers.replacements(family, **answers).items():
        monkeypatch.setitem(family.STAGES, name, stage)


def start(project: Project, *, run_id: str = RUN_ID, flow: str | None = FLOW,
          nodes: tuple[str, ...] = NODES) -> Any:
    module = graph()
    request = module.PlanningRequest(
        text=_answers.REQUEST, component=_answers.COMPONENT, flow=flow, nodes=nodes)
    return module.start_planning_run(
        request, install_root=project.install, workspace=project.workspace, run_id=run_id,
        settings_file=project.settings)


def decision(outcome: Any, action: str = "approve") -> dict[str, str]:
    answer = {"gate_id": outcome.gate.gate_id, "action": action}
    if outcome.gate.stage == "test_design":
        answer["priority"] = "high"
    return answer


def answer(project: Project, outcome: Any, action: str = "approve") -> Any:
    return graph().resume_planning_run(
        outcome.run_id, decision(outcome, action), install_root=project.install)


def advance_to(project: Project, outcome: Any, stage: str) -> Any:
    """Approve every gate before ``stage`` and return the outcome waiting at that gate."""
    for _ in range(8):
        assert outcome.status == "waiting_human", (outcome.status, project.record().failure)
        if outcome.gate.stage == stage:
            return outcome
        outcome = answer(project, outcome)
    raise AssertionError(f"the run never reached the gate of {stage}")


def run_to_end(project: Project, **request: Any) -> tuple[Any, list[Any]]:
    """Start a run and approve every gate; return the last outcome and the gates passed."""
    outcome = start(project, **request)
    gates: list[Any] = []
    while outcome.status == "waiting_human" and len(gates) < 12:
        gates.append(outcome.gate)
        outcome = answer(project, outcome)
    assert outcome.status == "completed", (outcome.status, project.record(outcome.run_id).failure)
    return outcome, gates
