"""DK-900f-1: the way in for Atlas is `submit` with a proof of the channel (ADR-085 3.4)."""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.run_answer import _support as sup

WRONG = [
    {"run_id": "gr-plan-9999"},
    {"interaction_id": "int-0000000000000999"},
    {"revision": 1},
    {"channel": "terminal"},
    {"response": {"free_text": "labelled live run"}},
]


def test_atlas_proof_through_run_command_records_channel_atlas(project):
    # covers: DK-900f-1
    # angle: criterion
    project.seed()
    args = project.submit_args("atlas")

    answered = project.finish(project.popen(args), json.dumps(sup.PLAIN))

    result = answered.ok()
    assert (result["run_id"], result["interaction_id"]) == (sup.RUN, sup.QID)
    assert result["accepted"] is True and result["replayed"] is False
    assert result["channel"] == "atlas" and result["recorded_at"]
    entry = project.entry()
    assert entry["channel"] == "atlas" and entry["answerer"]["kind"] == "human"
    assert project.finished()["answer"]["response"]["free_text"] == sup.ANSWER


@pytest.mark.parametrize("wrong", WRONG, ids=lambda w: next(iter(w)))
def test_proof_made_for_something_else_is_no_proof(project, wrong):
    # covers: DK-900f-1
    # angle: discrimination
    """Each input of the proof is bound; dropping one from the HMAC turns this green wrongly."""
    project.seed()
    signed = {"run_id": sup.RUN, "interaction_id": sup.QID, "revision": 0, "channel": "atlas",
              "response": sup.PLAIN, **wrong}
    proof = project.proof(signed["channel"], signed["run_id"], signed["interaction_id"],
                          signed["response"], signed["revision"])

    project.submit("atlas", proof=proof).refused("channel_unverified")

    project.assert_still_waiting()


def test_proof_from_another_installs_key_is_refused(project):
    # covers: DK-900f-1
    # angle: failure
    from kernel.interaction import channel_proof

    project.seed()
    other = channel_proof.load_or_create_key(project.base / "other user" / "leafcutter")
    proof = channel_proof.compute_proof(other, sup.RUN, sup.QID, 0, "atlas", sup.PLAIN)

    project.submit("atlas", proof=proof).refused("channel_unverified")

    project.assert_still_waiting()


def test_stale_revision_is_refused_and_nothing_recorded(project):
    # covers: DK-900f-1
    # angle: failure
    project.seed()
    project.submit("atlas", revision=3).refused("stale_revision")
    project.assert_still_waiting()


def test_key_under_the_run_root_is_refused(project):
    # covers: DK-900f-1
    # angle: failure
    """The kernel skill lets sessions read the run root, so the key may never lie there."""
    project.seed()
    proof = project.proof("atlas")
    project.config_dir = project.log_root / "leafcutter"

    project.submit("atlas", proof=proof).refused("key_location_refused")

    assert not list(project.log_root.rglob("answer.key"))
    project.assert_still_waiting()


def test_key_proof_and_answer_reach_no_log_and_no_event(project, caplog):
    # covers: DK-900f-1
    # angle: failure
    from kernel.interaction import channel_proof

    caplog.set_level("DEBUG")
    project.seed()
    words = "a very private answer 4711"
    response = {"free_text": words}
    proof = project.proof("atlas", response=response)
    answered = project.submit("atlas", response=response, proof=proof)
    answered.ok()
    project.finished()
    key = channel_proof.load_or_create_key(project.config_dir)

    seen = caplog.text + answered.err + answered.out
    for name in ("events.jsonl", "worker.log"):
        path = project.run_dir() / name
        seen += path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    for secret_text in (words, proof, key.hex()):
        assert secret_text not in seen, f"written to a log or event: {secret_text[:12]}..."
