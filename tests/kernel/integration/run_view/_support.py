"""
MODULE: tests.kernel.integration.run_view._support
GOAL: Real planning and build runs for the run list, and what the run command says about them.
BUSINESS CONTEXT: BO-4600f-1. The list must tell the truth about a run, so the runs here are
    driven through their real routes; only the model authors and outward steps are stand-ins.
ARCHITECTURE: Not a test module. Reuses the build-run and planning-run support.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any

from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.planning_run import _support as planning
from tests.kernel.run_list_support import ok

ACTIVE = ("running", "waiting_human", "waiting_host")


def planning_project(layout: Path, factory: Any, monkeypatch: Any) -> planning.Project:
    """A planning project in a private install copy with the recording commit step."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    install = factory.mktemp("planning-install") / "consumer" / ".leafcutter"
    shutil.copytree(Path(layout) / ".leafcutter", install)
    shutil.copyfile(planning.HERE / "_commit_stand_in.py",
                    install / "scripts" / "commit_changes.py")
    project = planning.make_project(install, factory.mktemp("planning"))
    planning.scenario(project, monkeypatch)
    return project


def build_project(layout: Path, factory: Any, monkeypatch: Any) -> build.Project:
    """A build project with its scenario set."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    project = build.make_project(
        build.install_copy(Path(layout), factory.mktemp("build-install")),
        factory.mktemp("build"))
    build.scenario(project, monkeypatch)
    return project


def shown(install: Path, run_id: str, capsys: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (list entry, status answer) of one run, from the real command."""
    listing = ok(["list"], install, capsys)
    (entry,) = [e for e in listing["runs"] if e["run_id"] == run_id]
    return entry, ok(["status", run_id], install, capsys)


def statuses(status: dict[str, Any]) -> dict[str, str]:
    """Return {step id: status} in step order."""
    return {step["id"]: step["status"] for step in status["step_list"]}


def watch_steps(monkeypatch: Any, record_file: Path) -> list[tuple[str, dict[str, str]]]:
    """Note run.json's step statuses at the start of every specialist call."""
    from kernel.standalone_agent import graph_node

    seen: list[tuple[str, dict[str, str]]] = []
    inner = graph_node.run_assignment

    def reading(assignment: dict[str, Any], **parameters: Any) -> Any:
        data = json.loads(record_file.read_text(encoding="utf-8"))
        seen.append((assignment["role"],
                     {step["id"]: step["status"] for step in data.get("steps") or []}))
        return inner(assignment, **parameters)

    monkeypatch.setattr(graph_node, "run_assignment", reading)
    return seen


def not_pending_after(steps: dict[str, str], step_id: str) -> dict[str, str]:
    """Return the steps after `step_id` that are not pending."""
    ids = list(steps)
    assert step_id in ids, f"no step {step_id} in {ids}"
    return {name: steps[name] for name in ids[ids.index(step_id) + 1:]
            if steps[name] != "pending"}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [test-writer]: Real runs for the review findings on the list. (#BO-4600f-1)
# ====================================================================
