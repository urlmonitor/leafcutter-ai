"""DK-900d-2-iv: what a person can do when a draft itself breaks the check.

The commands and the runs' processes are the real ones; only the model authors are scripted.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.run_continue import _support as real
from tests.kernel.integration.run_continue.conftest import (  # noqa: F401  (fixtures)
    planning_install, planning_run,
)

pytestmark = pytest.mark.shared_layout_reader

GENERATOR = "docs/product-truth/scripts/generate_product_truth.py"


def _commit(project: Any, text: str) -> None:
    (project.workspace / GENERATOR).parent.mkdir(parents=True, exist_ok=True)
    (project.workspace / GENERATOR).write_text(text, encoding="utf-8")
    sup.git(project.workspace, "add", GENERATOR)
    sup.git(project.workspace, "commit", "-q", "-m", "generator")


def test_a_new_run_starts_beside_the_failed_one_that_cannot_be_cancelled(
        planning_run, tmp_path):  # noqa: F811
    # covers: DK-900d-2-iv
    # angle: reachability
    run = planning_run("saved:author_mockdata")
    _commit(run.project, "raise KeyError('the draft holds no price')\n")
    run.release()
    assert run.settled() == "failed"
    first, failure = run.run_id, run.record().failure
    assert failure.code == "product_truth_check_unanswered"
    calls = len(run.calls())

    code, answer = run.command("cancel", first)
    assert code == 2, answer
    run.hold_at(None)
    run.resume()
    assert run.settled() == "failed" and len(run.calls()) == calls, "resume repeats the check alone"

    _commit(run.project, "")
    code, answer = run.command(
        "run", "plan-feature", "--request", str(tmp_path / "request.json"),
        "--workspace", str(run.project.workspace))
    assert code == 0, answer
    run.run_id = answer["run_id"]
    assert run.run_id != first
    assert run.settled() == "waiting_human", run.log()
    assert run.project.record(first).status.value == "failed", "the failed run stays as it is"
    assert real.until(lambda: len(run.calls()) > calls, "the new run's calls")
