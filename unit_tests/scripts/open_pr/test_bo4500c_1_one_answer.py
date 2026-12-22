"""
MODULE: unit_tests/scripts/open_pr/test_bo4500c_1_one_answer.py
GOAL: BO-4500c-1 - every call of the shared review step (templates/scripts/open_pr.py) ends in one
    machine-readable answer. The REAL step runs as a subprocess against a bare local origin and a
    stateful fake gh (see _bo4500c_support); nothing about the step is mocked.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from pathlib import Path

import pytest

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_support as S  # noqa: E402

OUTCOMES = ("opened", "reused", "refused", "failed")


def _world(tmp_path: Path, name: str = "w") -> S.World:
    root = tmp_path / name
    root.mkdir()
    return S.World(root)


def _run_outcome(tmp_path: Path, outcome: str):
    """One real call per outcome; returns (world, CompletedProcess)."""
    world = _world(tmp_path, outcome)
    if outcome == "reused":
        world.set_state(existing_prs=[{"number": 42, "url": "https://github.com/octo/demo/pull/42",
                                       "headRefName": S.BRANCH, "baseRefName": "main", "state": "OPEN"}])
    elif outcome == "refused":
        world.checkout("main")
    elif outcome == "failed":
        world.break_origin()
    return world, world.run()


def _all_four(tmp_path: Path) -> dict:
    return {o: _run_outcome(tmp_path, o) for o in OUTCOMES}


def test_each_outcome_prints_exactly_one_json_object_on_stdout(tmp_path):
    # covers: BO-4500c-1
    # angle: criterion
    for outcome, (_w, done) in _all_four(tmp_path).items():
        stripped = done.stdout.strip()
        assert stripped, f"{outcome}: stdout empty; stderr={done.stderr[-300:]!r}"
        decoder = json.JSONDecoder()
        obj, end = decoder.raw_decode(stripped)
        assert isinstance(obj, dict), outcome
        assert stripped[end:].strip() == "", f"{outcome}: extra text after the object"


def test_every_answer_carries_all_eleven_keys_with_null_when_not_applicable(tmp_path):
    # covers: BO-4500c-1
    # angle: criterion
    contract = json.loads(S.STEP_CONFIG.read_text())
    assert tuple(contract["answer_keys"]) == S.ANSWER_KEYS or set(contract["answer_keys"]) == set(S.ANSWER_KEYS)
    answers = {o: S.answer_of(done) for o, (_w, done) in _all_four(tmp_path).items()}
    for outcome, ans in answers.items():
        assert set(ans) == set(S.ANSWER_KEYS), (outcome, sorted(ans))
    for key in ("reason_code", "reason", "path_used", "detail"):
        assert key in answers["reused"] and answers["reused"][key] is None, key
    assert answers["refused"]["pr_number"] is None and answers["refused"]["path_used"] is None


def test_status_is_opened_reused_refused_failed_per_path(tmp_path):
    # covers: BO-4500c-1
    # angle: criterion
    for outcome, (_w, done) in _all_four(tmp_path).items():
        assert S.answer_of(done)["status"] == outcome


def test_pr_number_and_url_filled_only_on_opened_or_reused(tmp_path):
    # covers: BO-4500c-1
    # angle: criterion
    for outcome, (_w, done) in _all_four(tmp_path).items():
        ans = S.answer_of(done)
        if outcome in ("opened", "reused"):
            assert isinstance(ans["pr_number"], int) and not isinstance(ans["pr_number"], bool)
            assert isinstance(ans["pr_url"], str) and ans["pr_url"].startswith("https://")
        else:
            assert ans["pr_number"] is None and ans["pr_url"] is None, outcome
        if outcome == "reused":
            assert ans["pr_number"] == 42


def test_path_used_is_cli_or_rest_only_on_opened(tmp_path):
    # covers: BO-4500c-1
    # angle: criterion
    answers = {o: S.answer_of(done) for o, (_w, done) in _all_four(tmp_path).items()}
    assert answers["opened"]["path_used"] == "cli"
    for outcome in ("reused", "refused", "failed"):
        assert answers[outcome]["path_used"] is None, outcome
    rest_world = _world(tmp_path, "rest")
    rest_world.set_state(emu_block=True)
    rest = S.run_answer(rest_world)
    assert rest["status"] == "opened" and rest["path_used"] == "rest"


def test_reason_code_is_null_or_in_the_family_of_its_status(tmp_path):
    # covers: BO-4500c-1
    # angle: criterion
    families = json.loads(S.STEP_CONFIG.read_text())["status_families"]
    assert families, "config/open_pr_step.json must declare status_families"
    answers = {o: S.answer_of(done) for o, (_w, done) in _all_four(tmp_path).items()}
    for outcome in ("opened", "reused"):
        assert answers[outcome]["reason_code"] is None, outcome
    assert answers["refused"]["reason_code"].startswith("policy_")
    assert answers["failed"]["reason_code"].startswith("step_")
    mismatch = _world(tmp_path, "mismatch")
    mismatch.name_account()
    mismatch.set_state(switch_noop=True)
    unreadable = _world(tmp_path, "unreadable")
    unreadable.name_account()
    unreadable.set_state(status_exit=1)
    assert S.run_answer(mismatch)["reason_code"].startswith("policy_")
    assert S.run_answer(unreadable)["reason_code"].startswith("step_")


def test_refused_and_failed_carry_reason_and_verbatim_detail(tmp_path):
    # covers: BO-4500c-1
    # angle: criterion
    world = _world(tmp_path)
    error = "first line of the gh error\nsecond line: HTTP 502\nthird line\n"
    world.set_state(list_error=error)
    ans = S.run_answer(world)
    assert ans["status"] == "failed"
    assert isinstance(ans["reason"], str) and len(ans["reason"].split()) >= 3
    assert error in ans["detail"], ans["detail"]
    refused = S.answer_of(_run_outcome(tmp_path, "refused")[1])
    assert isinstance(refused["reason"], str) and refused["reason"].strip()


def test_plain_command_and_argument_list_subprocess_give_equal_answers(tmp_path):
    # covers: BO-4500c-1
    # angle: criterion
    plain_world = _world(tmp_path, "plain")
    list_world = _world(tmp_path, "list")
    plain = subprocess.run(shlex.join(plain_world.argv()), shell=True, cwd=plain_world.workspace,
                           env=plain_world.env(), capture_output=True, text=True, check=False,
                           timeout=60, stdin=subprocess.DEVNULL)
    listed = list_world.run()
    a, b = S.answer_of(plain), S.answer_of(listed)
    assert a["status"] == "opened"
    # the two worlds live in different temp folders; only path-free keys can be compared verbatim
    assert a == b


def test_step_needs_only_a_command_and_stdout(tmp_path):
    # covers: BO-4500c-1
    # angle: criterion
    world = _world(tmp_path)
    scrubbed = {k: v for k, v in world.env().items()
                if k in ("PATH", "HOME", "GIT_CONFIG_GLOBAL") or k.startswith(("GH_FAKE", "GIT_"))}
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    done = world.run(env=scrubbed, cwd=elsewhere)
    ans = S.answer_of(done)
    assert ans["status"] == "opened", ans


def test_no_accepted_input_names_a_workflow_engine_or_model(tmp_path):
    # covers: BO-4500c-1
    # angle: criterion
    assert S.STEP_SCRIPT.exists(), "templates/scripts/open_pr.py must exist"
    flags = set(re.findall(r"""["'](--[a-z][a-z0-9-]*)["']""", S.STEP_SCRIPT.read_text()))
    assert {"--workspace", "--title", "--title-file", "--body-file", "--base"} <= flags
    assert not [f for f in flags if re.search(r"langgraph|claude|agent|workflow|model|llm|gpt|anthropic", f)], flags
    world = _world(tmp_path)
    ans = S.run_answer(world, extra=["--use-model", "x"])
    assert ans["status"] == "refused" and ans["reason_code"] == "policy_unknown_option"
    assert S.STEP_SCRIPT.exists()


def test_internal_failure_leaves_stdout_empty(tmp_path, monkeypatch, capsys):
    # covers: BO-4500c-1
    # angle: criterion
    world = _world(tmp_path)
    step = S.load_step_module()
    for key, value in world.env().items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(world.workspace)

    class InjectedComposerFailure(RuntimeError):
        """Injected failure in the answer composer."""

    def boom(*_a, **_k):
        raise InjectedComposerFailure

    monkeypatch.setattr(json, "dumps", boom)
    monkeypatch.setattr(json, "dump", boom)
    if hasattr(step, "json"):
        monkeypatch.setattr(step.json, "dumps", boom)
    failed_loudly = False
    code = None
    try:
        code = step.main(world.argv()[2:])
    except (RuntimeError, SystemExit):
        failed_loudly = True
    out = capsys.readouterr().out
    assert out == "", f"stdout must stay empty on an internal failure, got {out!r}"
    assert failed_loudly or code not in (0, None)


def test_open_pr_cli_is_reachable_and_answers_opened_with_exit_zero(tmp_path):
    # covers: BO-4500c-1
    # angle: reachability
    opened_world, opened = _run_outcome(tmp_path, "opened")
    assert S.answer_of(opened)["status"] == "opened"
    assert opened.returncode == 0
    # the answer is consumed in control flow: the review really exists and the branch really went out
    assert [c["number"] for c in opened_world.state()["created"]] == [S.answer_of(opened)["pr_number"]]
    assert S.BRANCH in opened_world.origin_refs()
    _w, refused = _run_outcome(tmp_path, "refused")
    assert S.answer_of(refused)["status"] == "refused"
    assert refused.returncode == 1


pytestmark = pytest.mark.filterwarnings("ignore")
