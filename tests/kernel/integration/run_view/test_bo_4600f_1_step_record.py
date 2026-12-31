"""Red-first test of BO-4600f-1: the build route records its step list and subject in run.json,
and the list reports what the file says."""

from __future__ import annotations

import json

import pytest

from tests.kernel import run_view_support as view
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run._support import install, project  # noqa: F401
from tests.kernel.run_list_support import ok

pytestmark = pytest.mark.shared_layout_reader
STATUSES = {"done", "running", "waiting_human", "waiting_host", "pending", "skipped", "failed"}
ACTORS = {"human", "llm", "jev", "deterministic"}


def test_step_list_recorded_at_start_is_read_back_from_run_json(
    project, monkeypatch, capsys,  # noqa: F811
):
    # covers: BO-4600f-1
    # angle: real_artifact
    from kernel.persistence.base import RunRecord

    sup.scenario(project, monkeypatch)
    # as the `run` command writes the record before the route adopts it
    project.store().create_run(RunRecord(
        run_id=sup.RUN_ID, root_task_id="route:build-feature", route="build-feature",
        subject_ids=[sup._answers.AC_ID]))
    sup.start(project)
    path = project.log_root / "runs" / sup.RUN_ID / "run.json"
    data = json.loads(path.read_text(encoding="utf-8"))

    steps = data.get("steps")
    assert steps, f"run.json records no step list: {sorted(data)}"
    assert data.get("subject"), "run.json records no subject"
    for step in steps:
        assert step["id"] and step["label"], step
        assert step["actor_kind"] in ACTORS and step["status"] in STATUSES, step
    done = sum(step["status"] in ("done", "skipped") for step in steps)
    assert 0 < done < len(steps), "the run waits for its checks: some steps done, not all"

    def listed() -> dict:
        return view.readable(ok(["list"], project.install, capsys), sup.RUN_ID)

    entry = listed()
    assert entry["name"] == f"Build: {data['subject']}"
    assert entry["progress"] == view.progress(done, len(steps))

    # a step list that differs from the route's definition: the file wins
    data["steps"] = [*steps, {"id": "later", "label": "Later", "actor_kind": "deterministic",
                              "status": "pending"}]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert listed()["progress"] == view.progress(done, len(steps) + 1)
