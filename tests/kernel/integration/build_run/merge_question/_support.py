"""
MODULE: tests.kernel.integration.build_run.merge_question._support
GOAL: A real build run that opened pull request 1602 and waits for its checks, the GitHub it
    sees (a bare repository and the shared stand-in) and the person's commands.
BUSINESS CONTEXT: BO-4600i-1-vii. A merge cannot be undone, so every claim is checked from
    outside the run: the calls made to `gh`, the pull requests and main of the bare repository.
ARCHITECTURE: Not a test module. Built on build_run/answer/_support.py. Each run has a private
    install: commit and catch-up are the build tests' stand-ins, open_pr is _open_pr.py and
    everything else, the shared merge step included, is what build.py deploys (the
    real open_pr stays importable beside its stand-in).
    The interface the coder must provide:

kernel/graphs/build_run
    resume_build_run(run, {"event": "checks", ...}) with checks_done == checks_total returns
        status "waiting_human" and gate (choices "merge", "request_changes", "leave_open");
        "completed" without a question for a pull request already merged; a gate decision or a
        further notification at this question raises DecisionRefused
    read_build_state(...)["merged"]           True only for a merge GitHub confirms
<install>/scripts/merge_pr.py                 the shared merge step (templates/scripts/)
<install>/config/merge_pr_step.json           its contract; key "merge_method":
                                              "merge" | "squash" | "rebase"
`gh` calls the stand-in answers               auth status/switch, pr view --json, api GETs and
    pr merge <number|url> --merge|--squash|--rebase --match-head-commit <sha> [--repo R]
The question's text                           "Merge pull request 1602?", the branch, the address
    and the required checks: green | passed | successful for all green; red | failed plus the
    check's name otherwise; "no required check(s)" when the branch requires none.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any, cast

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.answer import _support as ans
from tests.kernel.integration.run_answer._support import Person
from tests.kernel.integration.run_feedback import _gh_stand_in as gh

HERE = Path(__file__).resolve().parent
HOST = "github.invalid"
ORIGIN = f"https://{HOST}/shop/plants.git"
NUMBER = 1602
OTHERS = {1601: "ac/UXP-900a-1", 1603: "ac/UXP-930a-1"}
URL = f"https://{HOST}/shop/plants/pull/{NUMBER}"
QUESTION = f"Merge pull request {NUMBER}?"
CHOICES = ["leave_open", "merge", "request_changes"]
CHECKS = ("lint", "unit", "types", "build", "docs", "security")
#: The stand-in `gh` is a shebang script; Windows would start the real one.
LINUX_ONLY = pytest.mark.skipif(os.name == "nt", reason="needs the shebang `gh` stand-in")


def private_install(layout: Path, base: Path) -> Path:
    """A copy of the deployed install for one run; only the three outward steps are replaced."""
    target = base / "consumer" / ".leafcutter"
    shutil.copytree(Path(layout) / ".leafcutter", target)
    for name in ("commit_changes.py", "sync_with_main.py"):
        shutil.copyfile(sup.HERE / "_stand_ins.py", target / "scripts" / name)
    step = target / "scripts" / "open_pr.py"
    shutil.copyfile(step, step.with_name("open_pr_deployed.py"))
    shutil.copyfile(HERE / "_open_pr.py", step)
    return target


def make_github(project: sup.Project, patch: Any, *, required: tuple = CHECKS) -> gh.GitHub:
    """A bare origin with main and two other open pull requests, served by the stand-in."""
    base = project.workspace.parent
    bare = base / "origin.git"
    sup.git(project.workspace, "init", "-q", "--bare", "-b", "main", str(bare))
    sup.git(project.workspace, "remote", "add", "origin", ORIGIN)
    sup.git(project.workspace, "config", f"url.{bare.as_posix()}.insteadOf", ORIGIN)
    tree = sup.git(project.workspace, "rev-parse", "HEAD^{tree}").strip()
    pushed = ["HEAD:refs/heads/main"]
    for number, branch in OTHERS.items():
        other = sup.git(project.workspace, "commit-tree", tree, "-p", "HEAD", "-m",
                        f"the work of {number}").strip()
        pushed.append(f"{other}:refs/heads/{branch}")
    sup.git(project.workspace, "push", "-q", "origin", *pushed)
    github = gh.install(patch, base)
    github.show(branch=_answers.BRANCH, rules=required)
    github.host_origin(bare, host=HOST, number=NUMBER,
                       branches={NUMBER: _answers.BRANCH, **OTHERS})
    return github


class MergeRun(ans.Waiting):
    """One build run and the GitHub it delivers to."""

    github: gh.GitHub
    required: tuple[str, ...]

    def main_head(self) -> str:
        bare = self.github.read()["origin"]
        return sup.git(self.project.workspace, "--git-dir", bare, "rev-parse", "main").strip()

    def show_checks(self, done: int, *, failed: tuple[str, ...] = ()) -> None:
        self.github.change(checks={
            name: "pending" if index >= done else "failure" if name in failed else "success"
            for index, name in enumerate(self.required)})

    def tell(self, done: int | None = None, *, merged: bool = False,
             failed: tuple[str, ...] = (), **extra: Any) -> Any:
        """Show the checks on GitHub and tell the run, as the watcher does."""
        total = len(self.required)
        done = total if done is None else done
        self.show_checks(done, failed=failed)
        event = {"event": "checks", "checks_done": done, "checks_total": total,
                 "merged": merged, **extra}
        return sup.graph().resume_build_run(
            self.run_id, event, install_root=self.project.install)

    def ask(self, **checks: Any) -> Any:
        """Finish the checks and return the gate of the question the run then waits at."""
        out = self.tell(**checks)
        assert out.status == "waiting_human", (out.status, self.record().failure)
        self.outcome = out
        return out.gate

    def listed(self) -> list[dict[str, Any]]:
        """The questions of this run in the one list of open questions."""
        code, answer = self.command("answer", console=Person())
        assert code == 0, answer
        return [item for item in answer["questions"] if item["run_id"] == self.run_id]

    def decide(self, choice: str) -> str:
        """Answer the question open now and return the status the run then stops at."""
        (asked,) = self.listed()
        self.accepted({"choice_id": choice}, channel="atlas",
                      interaction_id=asked["interaction_id"])
        return self.settled()

    def branch_head(self, branch: str) -> str:
        bare = self.github.read()["origin"]
        return sup.git(self.project.workspace, "--git-dir", bare, "rev-parse", branch).strip()

    def merge_calls(self) -> list[list[str]]:
        """Every attempt to merge through `gh`, the refused ones too."""
        return [call for call in self.github.calls()
                if call[:2] == ["pr", "merge"] or any(item.endswith("/merge") for item in call)]

    def merges(self) -> list[dict[str, Any]]:
        return self.github.read()["merges"]

    def assert_nothing_merged(self) -> None:
        assert self.merge_calls() == [] and self.merges() == []
        assert self.github.pull(NUMBER)["state"] == "OPEN"

    def why(self) -> str:
        return self.record().last_status_change.why


def started(layout: Path, base: Path, patch: pytest.MonkeyPatch, *,
            required: tuple = CHECKS) -> MergeRun:
    """Start a build run as the run command does; it pushes and waits for its checks."""
    from kernel.graphs import worker

    base.mkdir(parents=True, exist_ok=True)
    ans.prepare_environment(patch)
    project = sup.make_project(private_install(layout, base), base)
    github = make_github(project, patch, required=required)
    begun = worker.start_run(
        ["build-feature", _answers.AC_ID, "--workspace", str(project.workspace)],
        project.install, worker_command=ans.DEAD_WORKER)
    sup.scenario(project, patch)
    module = sup.graph()
    outcome = module.start_build_run(
        module.BuildRequest(_answers.AC_ID), install_root=project.install,
        workspace=project.workspace, run_id=begun["run_id"], settings_file=project.settings)
    made = MergeRun(cast(Any, project), base / "user config" / "leafcutter", patch, outcome)
    made.github, made.required = github, required
    assert outcome.status == "waiting_host", (outcome.status, made.record().failure)
    assert github.pull(NUMBER)["head"] == project.head(), "the run did not push its commit"
    project.calls.clear()
    return made
