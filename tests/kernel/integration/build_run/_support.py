"""
MODULE: tests.kernel.integration.build_run._support
GOAL: A private install, a small temporary git repository holding one approved requirement, and
    the drivers of the build run, shared by the DK-900b-1 and DK-900b-1-ii tests.
BUSINESS CONTEXT: DK-900b-1. The gates, the changelog, the claim, the wrong-version runs and the
    test writer's and coder's admission are the real ones; only the model authors and the three
    shared steps that would leave the machine are stand-ins.
ARCHITECTURE: Not a test module. Record shape, method names and style follow the planning run
    (tests.kernel.integration.planning_run). The interface the coder must provide:

kernel/graphs/build_run/  (a package; ``routes.py`` imports the first two names)
    BuildRequest(*subject_ids, **fields)      exactly one requirement id -> .ac_id;
        none or two: ValueError; an unknown field: TypeError
    start_build_run(request, *, install_root: Path, workspace: Path, run_id: str | None = None,
        settings_file: Path | None = None) -> BuildOutcome
        Adopts the run record that exists under run_id. Returns when the run completed, failed
        or waits; a start that is not allowed returns status "failed" and records why.
    resume_build_run(run_id, decision: Mapping, *, install_root: Path) -> BuildOutcome
        merge watch: {"event": "checks", "checks_done", "checks_total", "merged"}, plus
            "pr_number" (required with merged or closed) and "closed"
    read_build_state(run_id, *, install_root: Path) -> Mapping
        ac_id, branch, model_steps, code_steps
    BuildOutcome: run_id, status, gate (PendingGate | None), usage_total (Mapping)
    PendingGate: as the planning run's (gate_id, stage, choices, interaction_id)

Step runs (kernel.persistence, as the planning run adds them), in order (ORDER below). A code
step's ``output`` is its script's parsed JSON answer, unchanged.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.run_feedback import _gh_stand_in as gh

HERE = Path(__file__).resolve().parent
RUN_ID = "gr-build-00000301"
ORDER = [
    ("assemble_context", "code"), ("write_failing_tests", "model"), ("red_gate", "code"),
    ("implement", "model"), ("green_gate", "code"), ("review", "model"),
    ("changelog_entry", "code"), ("stage_knowledge", "code"),
    ("prepare_wrong_versions", "model"), ("wrong_version_check", "code"), ("mark_done", "code"),
    ("commit", "code"), ("catch_up_with_main", "code"), ("push", "code"),
    ("watch_merge", "code"), ("watch_merge", "code"),
]
MODEL_STEPS = [node for node, kind in ORDER if kind == "model"]
FIELDS = ("input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens", "calls")
STAND_INS = ("commit_changes.py", "sync_with_main.py", "open_pr.py")
_COPIES: dict[Path, Path] = {}


def graph() -> Any:
    """The build route; the package this lane adds."""
    return importlib.import_module("kernel.graphs.build_run")


def git(workspace: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(workspace), *args], capture_output=True,
                          encoding="utf-8", check=False)
    assert done.returncode == 0, (args, done.stderr)
    return done.stdout


def _put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def make_workspace(base: Path, *, branch: str = _answers.BRANCH,
                   changes: dict[str, Any] | None = None, others: tuple = ()) -> Path:
    """A real repository holding the requirement and its unchanged code, level with origin/main."""
    workspace = base / "build workspace"  # the space catches a command passed through a shell
    _put(workspace / _answers.SOURCE_PATH, _answers.BEFORE)
    _put(workspace / "unit_tests" / "test_existing.py", "def test_existing():\n    assert True\n")
    _put(workspace / ".gitignore", "__pycache__/\n.pytest_cache/\n")
    _put(workspace / "changelogs" / ".gitkeep", "")
    _put(workspace / "docs" / "INDEX.md", "# Index\n")
    for record in ({**_answers.RECORD, **(changes or {})}, *others):
        path = workspace / "docs" / "acceptance-criteria" / _answers.COMPONENT
        _put(path / f"{record['id']}.yaml", yaml.safe_dump(record, sort_keys=False))
    git(workspace, "init", "-q", "-b", branch)
    for key, value in (("user.email", "build@example.invalid"), ("user.name", "Build"),
                       ("core.autocrlf", "false"), ("core.hooksPath", "no-hooks")):
        git(workspace, "config", key, value)
    git(workspace, "add", "-A")
    git(workspace, "commit", "-q", "-m", "stores")
    git(workspace, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(workspace, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    return workspace


def install_copy(layout: Path, base: Path) -> Path:
    """A private copy of the deployed install whose three outward steps are stand-ins."""
    if layout not in _COPIES:
        target = base / "consumer" / ".leafcutter"
        shutil.copytree(layout / ".leafcutter", target)
        for name in STAND_INS:
            shutil.copyfile(HERE / "_stand_ins.py", target / "scripts" / name)
        _COPIES[layout] = target
    return _COPIES[layout]


@pytest.fixture
def install(shared_reference_layout, tmp_path_factory) -> Path:
    return install_copy(Path(shared_reference_layout), tmp_path_factory.mktemp("build-install"))


@dataclass
class Project:
    """One run's install, workspace, run root and model-step settings."""

    install: Path
    workspace: Path
    log_root: Path
    settings: Path
    calls: list[dict[str, Any]] = field(default_factory=list)
    """Every specialist assignment sent to run_assignment, in order."""
    usage: list[dict[str, int]] = field(default_factory=list)
    outcomes: list[Any] = field(default_factory=list)

    def store(self) -> Any:
        from kernel.persistence.run_store import FileRunStore

        return FileRunStore(self.log_root)

    def steps(self) -> list[Any]:
        return self.store().read_step_runs(RUN_ID)

    def nodes(self) -> list[str]:
        return [step.node_id for step in self.steps()]

    def step(self, node: str) -> Any:
        return [step for step in self.steps() if step.node_id == node][-1]

    def record(self) -> Any:
        return self.store().get_run(RUN_ID)

    def requirement(self) -> dict[str, Any]:
        return yaml.safe_load((self.workspace / _answers.RECORD_PATH).read_text(encoding="utf-8"))

    def step_calls(self, name: str | None = None) -> list[dict[str, Any]]:
        log = self.workspace.parent / "step-calls.jsonl"
        if not log.is_file():
            return []
        calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        return [call for call in calls if name in (None, call["step"])]

    def head(self) -> str:
        return git(self.workspace, "rev-parse", "HEAD").strip()


def make_project(install_root: Path, base: Path, **workspace: Any) -> Project:
    log_root = base / "durable" / "logs"
    log_root.mkdir(parents=True)
    _put(install_root / "config" / "knowledge_sink.json",
         json.dumps({"operational_log_root": str(log_root)}))
    settings = base / "model-steps.json"
    _put(settings, json.dumps(
        {"default": {"provider": "scripted", "model_tier": "tier-under-test"}}))
    return Project(install_root, make_workspace(base, **workspace), log_root, settings)


@pytest.fixture
def project(install, tmp_path, monkeypatch) -> Project:
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    made = make_project(install, tmp_path)
    gh.install(monkeypatch, made.workspace.parent)
    return made


#: The required checks of the repository, as its rules on GitHub name them.
REQUIRED = tuple(f"ci-{number}" for number in range(1, _answers.TOTAL_CHECKS + 1))


def tell_github(project: Project, event: dict) -> None:
    """Make the GitHub stand-in show what a truthful notification says."""
    if gh.STATE not in os.environ:
        return
    if "origin" not in git(project.workspace, "remote").split():
        git(project.workspace, "remote", "add", "origin", f"https://github.com/{gh.SLUG}.git")
    state = "MERGED" if event.get("merged") else "CLOSED" if event.get("closed") else "OPEN"
    done = event.get("checks_done", 0)
    gh.GitHub(Path(os.environ[gh.STATE])).show(
        pr_state=state, head=project.head(), branch=_answers.BRANCH, rules=REQUIRED,
        checks={name: "success" if index < done else "pending"
                for index, name in enumerate(REQUIRED)})


def scenario(project: Project, patch: Any, **answers: Any) -> None:
    graph()
    gh.install(patch, project.workspace.parent)
    _answers.install(patch.setattr, project.calls, project.usage, **answers)


def start(project: Project, *, run_id: str = RUN_ID) -> Any:
    module = graph()
    outcome = module.start_build_run(
        module.BuildRequest(_answers.AC_ID), install_root=project.install,
        workspace=project.workspace, run_id=run_id, settings_file=project.settings)
    project.outcomes.append(outcome)
    return outcome


def checks(done: int, *, total: int = _answers.TOTAL_CHECKS, merged: bool = False) -> dict:
    """One CI notification (DK-900b-1-i owns how it arrives and may change its fields)."""
    number = {"pr_number": 301} if merged else {}  # the stand-in review step's answer
    return {"event": "checks", "checks_done": done, "checks_total": total, "merged": merged,
            **number}


def notify(project: Project, done: int, *, merged: bool = False) -> Any:
    tell_github(project, checks(done, merged=merged))
    outcome = graph().resume_build_run(
        RUN_ID, checks(done, merged=merged), install_root=project.install)
    project.outcomes.append(outcome)
    return outcome


def drive(project: Project, tests: str, *args: str) -> dict:
    """One command of the installed-copy driver in a fresh, isolated process."""
    if args[0] == "resume":
        tell_github(project, json.loads(args[2]))
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(HERE / "_driver.py"),
               str(HERE / "_answers.py"), str(project.install), tests, *args]
    done = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                          cwd=project.workspace.parent, timeout=900)
    assert done.returncode == 0, (done.stdout + done.stderr)[-4000:]
    return json.loads(done.stdout.strip().splitlines()[-1])
