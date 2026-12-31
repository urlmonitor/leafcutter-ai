"""
MODULE: tests.kernel.integration.planning_run.edit._support
GOAL: A planning run waiting at the business-analyst gate with 25 drafted records, and the
    person's "edit" answer to it.
BUSINESS CONTEXT: DK-900d-3. The first analyst step reports 52,000 tokens.
ARCHITECTURE: Built on answer/_support.py: the real start operation, the real command surface and
    the real worker process, with the scripted provider only. The names the tests fix: the choices
    ``edit`` and ``redraft``, the feedback as the answer's ``free_text``. No state key is fixed.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer import _support as ans
from tests.kernel.integration.planning_run.edit import _analyst
from tests.kernel.integration.planning_run.edit._analyst import FEEDBACK

WORKER = Path(__file__).resolve().parent / "_worker.py"
EDIT = {"choice_id": "edit", "free_text": FEEDBACK}
FIRST_USAGE = {"input_tokens": 50000, "output_tokens": 2000, "cache_write_tokens": 500,
               "cache_read_tokens": 700, "calls": 1}
_BA_CALL = 5
"""The business analyst's place among the provider calls of this run."""


def at_ba_gate(install: Path, base: Path, monkeypatch: pytest.MonkeyPatch) -> ans.Waiting:
    """Bring a fresh planning run to the business-analyst gate with 25 drafted records."""
    from kernel.standalone_agent import output, providers

    monkeypatch.setattr(output, "write_batch", _analyst.publish)
    monkeypatch.setitem(providers._FAMILIES, "ba", _analyst.wrapped(providers._FAMILIES["ba"]))
    real_usage = sup._distinct_usage
    monkeypatch.setattr(sup, "_distinct_usage", lambda number: (
        dict(FIRST_USAGE) if number == _BA_CALL else real_usage(number)))
    run = ans.waiting_at(install, base, monkeypatch, "ba")
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(WORKER), str(sup.ROOT),
               str(run.project.install), str(run.calls_file)]
    monkeypatch.setattr(run, "worker_command", lambda: list(command))
    assert len(drafts(run)) == 25, sorted(drafts(run))
    return run


def state(run: ans.Waiting) -> dict[str, Any]:
    return dict(sup.graph().read_planning_state(run.run_id, install_root=run.project.install))


def drafts(run: ans.Waiting) -> dict[str, str]:
    """The new requirement records the gate shows, by id (the feature's own record aside)."""
    found = state(run)
    wanted = set(found["stage_ids"]["ba"])
    return {Path(path).stem: path for path in found["files"] if Path(path).stem in wanted}


def pending(run: ans.Waiting) -> dict[str, Any]:
    """The one question `leafcutter status` shows."""
    code, shown = run.command("status", run.run_id)
    assert code == 0, shown
    (asked,) = shown["pending_interactions"]
    return asked


def offered(run: ans.Waiting) -> set[str]:
    return {choice["id"] for choice in pending(run)["choices"]}


def answer_now(run: ans.Waiting, response: dict[str, str]) -> str:
    """Submit an answer to the question pending now and wait for the run to stop again."""
    run.accepted(response, interaction_id=pending(run)["interaction_id"])
    return run.settled()


def edit(run: ans.Waiting) -> None:
    """Choose "edit" at the gate and wait until the run waits again."""
    assert "edit" in offered(run), f"the business-analyst gate offers {sorted(offered(run))}"
    status = answer_now(run, EDIT)
    assert status == "waiting_human", (status, run.record().failure)


def analyst_steps(run: ans.Waiting) -> list[Any]:
    return [step for step in run.project.steps(run.run_id) if step.node_id == "author_ba"]


def analyst_goals(run: ans.Waiting) -> list[str]:
    """The starting context of every analyst provider call made by the answering processes."""
    log = run.project.workspace.parent / "analyst-calls.jsonl"
    if not log.is_file():
        return []
    return [json.loads(line)["goal"] for line in log.read_text(encoding="utf-8").splitlines()]


def sections(goal: str) -> list[str]:
    """The state keys a starting context has a section for."""
    return re.findall(r"^## (\w+)$", goal, flags=re.MULTILINE)
