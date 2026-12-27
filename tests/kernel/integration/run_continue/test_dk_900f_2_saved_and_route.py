"""DK-900f-2: a saved result is adopted, a planning run continues too, a changed route refuses."""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.run_continue import _support as sup

pytestmark = pytest.mark.shared_layout_reader


def test_a_result_saved_before_the_process_died_is_adopted_and_counted_once(build_run):
    # covers: DK-900f-2
    # angle: discrimination
    run = build_run("saved:implement")
    run.kill()
    assert run.nodes() == sup.FIRST_FOUR, "the coder's result.json is written"
    run.hold_at(None)

    run.resume()

    assert run.settled() == "waiting_host", (run.record().failure, run.log())
    assert run.roles().count("python-coder") == 1, run.roles()
    assert run.nodes().count("implement") == 1, run.nodes()
    run.assert_usage_counted_once()


def test_a_killed_planning_run_is_reported_dead_and_continues_to_its_gate(planning_run):
    # covers: DK-900f-2
    # angle: boundary
    run = planning_run("saved:author_mockdata")
    run.kill()
    paid, saved = run.roles(), run.nodes()
    dead = run.status()
    assert (dead.get("process_alive"), dead.get("can_continue")) == (False, True), dead
    assert run.listed().get("process_alive") is False
    waiting, _ = run.spawn_wait()
    code, woken = sup.answer_of(waiting, "wait on the dead planning run")
    assert (code, woken.get("process_alive")) == (0, False), woken
    run.hold_at(None)

    run.resume()

    assert run.settled() == "waiting_human", (run.record().failure, run.log())
    assert run.roles() == paid, "the author whose result was saved is not asked again"
    assert run.nodes()[:len(saved)] == saved
    assert run.nodes().count("author_mockdata") == 1, run.nodes()
    assert [item["addressee"] for item in run.status()["pending_interactions"]] == ["person"]
    run.assert_usage_counted_once()


def test_a_changed_route_refuses_continue_and_changes_nothing(build_run):
    # covers: DK-900f-2
    # angle: failure
    run = build_run(sup.GREEN_GATE)
    run.kill()
    run.hold_at(None)
    path = run.run_dir() / "run.json"
    original = path.read_bytes()
    saved = json.loads(original)
    recorded = saved.get("route_fingerprint", "")
    assert recorded.startswith("sha256:"), "a run records its route's fingerprint at its start"
    other = "sha256:" + "0" * 64
    path.write_text(json.dumps({**saved, "route_fingerprint": other}), encoding="utf-8")
    before = run.files()

    code, refused = run.command("resume", run.run_id)

    assert code == 2, refused
    assert other in refused["reason"]["text"] and recorded in refused["reason"]["text"], refused
    assert run.files() == before and len(run.starts()) == 1

    path.write_bytes(original)
    run.resume()
    assert run.settled() == "waiting_host", (run.record().failure, run.log())
