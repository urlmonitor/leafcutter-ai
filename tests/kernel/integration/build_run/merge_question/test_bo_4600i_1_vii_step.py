"""BO-4600i-1-vii: the shared merge step's answer, its account rule, and no token anywhere."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import jsonschema
import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.merge_question import _step as step
from tests.kernel.integration.build_run.merge_question import _support as mq

pytestmark = [pytest.mark.shared_layout_reader, mq.LINUX_ONLY]

ROOT = Path(__file__).resolve().parents[5]
MERGE = {"choice_id": "merge"}
MARKER = "ghp_MarkerTokenOfTheMergeTests0123456789"


def _answer_of(call: dict, contract: dict) -> dict:
    """One call printed one JSON object that keeps the step's contract."""
    answer = json.loads(call["stdout"])  # raises on a second object or any other text
    assert isinstance(answer, dict), call
    assert set(answer) == set(contract["answer_keys"]), (sorted(answer), contract["answer_keys"])
    assert answer["answer_version"] == contract["answer_version"]
    assert answer["status"] in contract["statuses"], answer
    families = contract["status_families"][answer["status"]]
    if not families:
        assert answer["reason_code"] is None and call["exit"] == 0, (answer, call["exit"])
        return answer
    declared = [code for name in families for code in contract["reason_codes"][name]]
    assert answer["reason_code"] in declared, (answer, declared)
    assert answer["reason"] and call["exit"] != 0, (answer, call["exit"])
    return answer


@pytest.mark.parametrize("behaviour,merged", [
    (None, True), ("lose_reply", True), ("false_success", False), ("move_head", False),
], ids=["merged", "lost_reply", "false_success", "pushed_during_the_merge"])
def test_the_merge_step_answers_one_json_object_that_keeps_its_declared_contract(
    behaviour, merged, started,
):
    # covers: BO-4600i-1-vii
    # angle: seam
    run = started()
    run.ask()
    path = run.project.install / "config" / "merge_pr_step.json"
    assert path.is_file(), "the install has no config/merge_pr_step.json"
    contract = json.loads(path.read_text(encoding="utf-8"))
    schema = ROOT / "config" / "merge_pr_step.schema.json"
    assert schema.is_file(), "config/merge_pr_step.schema.json is missing"
    jsonschema.validate(contract, json.loads(schema.read_text(encoding="utf-8")))
    log = step.observe(run)
    run.github.change(on_merge=behaviour)

    run.accepted(MERGE, channel="atlas")
    run.settled()

    made = step.calls(log)
    assert made, "the run did not go through scripts/merge_pr.py"
    answers = [_answer_of(call, contract) for call in made]
    assert (not contract["status_families"][answers[-1]["status"]]) is merged, answers
    assert answers[-1]["account"] == "stand-in", answers[-1]
    assert not [call for call in run.github.calls() if call[:2] == ["auth", "switch"]]


@pytest.mark.parametrize("case", ["logged_in", "switch_does_nothing", "not_logged_in"])
def test_the_merge_step_follows_the_account_rule_of_the_install_configuration(case, started):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = started()
    gate = run.ask()
    step.name_account(run, step.ACCOUNT)
    log = step.observe(run)
    logins = ["somebody-else"] if case == "not_logged_in" else ["somebody-else", step.ACCOUNT]
    run.github.change(accounts=logins, active="somebody-else",
                      switch_does_nothing=case == "switch_does_nothing")
    run.monkeypatch.setenv("GH_TOKEN", MARKER)
    run.monkeypatch.setenv("GITHUB_TOKEN", MARKER)
    before = len(run.github.calls())

    submitted = run.submit(MERGE, channel="atlas")
    status = run.settled()

    since = run.github.calls()[before:]
    answers = [json.loads(call["stdout"]) for call in step.calls(log)]
    if case == "logged_in":
        assert status == "completed", run.record().failure
        assert len(run.merges()) == 1 and answers[-1]["account"] == step.ACCOUNT, answers
        merge_at = next(i for i, call in enumerate(since) if call[:2] == ["pr", "merge"])
        switch_at = next(i for i, call in enumerate(since) if call[:2] == ["auth", "switch"])
        assert switch_at < merge_at and step.ACCOUNT in since[switch_at], since
        assert any(call[:2] == ["auth", "status"] for call in since[switch_at:merge_at]), since
        sent = run.github.environments()[before:][merge_at]
        assert sent["GH_TOKEN"] is None and sent["GITHUB_TOKEN"] is None, "a token was passed on"
        return
    assert run.merge_calls() == [] and run.merges() == [], run.merge_calls()
    assert status != "completed", run.why()
    said = step.reasons(run, asked=gate.interaction_id, submitted=submitted)
    assert step.ACCOUNT in said, said
    if case == "switch_does_nothing":
        assert answers, "the step, which alone switches the account, was not asked"
        assert "account_mismatch" in str(answers[-1]["reason_code"]), answers[-1]


def _holding_the_marker(*folders: Path) -> list[str]:
    return [str(path) for folder in folders for path in folder.rglob("*")
            if path.is_file() and MARKER.encode() in path.read_bytes()]


@pytest.mark.parametrize("behaviour", [None, "leak_fail"], ids=["merged", "failed_echoing_it"])
def test_no_token_reaches_the_output_the_run_folder_or_the_logs(behaviour, started, caplog):
    # covers: BO-4600i-1-vii
    # angle: failure
    caplog.set_level(logging.DEBUG)
    run = started()
    run.monkeypatch.setenv("GH_TOKEN", MARKER)
    run.monkeypatch.setenv("GITHUB_TOKEN", MARKER)
    step.name_account(run, step.ACCOUNT)
    run.github.change(secret=MARKER, accounts=[step.ACCOUNT], active=step.ACCOUNT)
    run.ask()
    log = step.observe(run)
    run.github.change(on_merge=behaviour)

    submitted = run.submit(MERGE, channel="atlas")
    status = run.settled()

    assert len(run.merge_calls()) == 1, "the merge that could echo the token did not happen"
    assert (status == "completed") is (behaviour is None), run.why()
    made = step.calls(log)
    assert made, "the run did not go through scripts/merge_pr.py"
    state = sup.graph().read_build_state(run.run_id, install_root=run.project.install)
    printed = [json.dumps(made), json.dumps(submitted[1]), json.dumps(run.listed()),
               json.dumps(run.command("status", run.run_id)[1]), caplog.text,
               json.dumps(dict(state), default=str)]
    assert not [text[:300] for text in printed if MARKER in text]
    assert _holding_the_marker(run.project.log_root, run.project.workspace) == []
