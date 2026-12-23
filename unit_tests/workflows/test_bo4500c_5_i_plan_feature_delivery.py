"""
MODULE: unit_tests/workflows/test_bo4500c_5_i_plan_feature_delivery.py
GOAL: BO-4500c-5-i -- plan-feature delivers its authoring branch through the shared review step
    (templates/scripts/open_pr.py) and reports undelivered whenever the answer is not opened or reused.
    Every test runs the REAL deliverAuthoringBranch of plan-feature.js; some also run the REAL step.
    The route-level reading of the result is in test_bo4500c_5_i_route_delivery.py.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import _bo4500c5i_support as B  # noqa: E402
from template_compiler import inject_config  # noqa: E402

AC = "BO-4500c-5-i"
# a path with a space, a double quote, a dollar sign and a backtick: every character a shell treats specially
NASTY_NAME = 'w x"y$HOME`z'
NASTY_PATH = '/tmp/my wt"q$HOME`id`/ws'
STEP_COMMAND = 'python3 "{{config.output_root}}/scripts/open_pr.py"'
EXPECTED_BLOCKS = {"BO-3900-PATH-HELPERS", "WORKSPACE-ANSWER", "PAUSE-STORE"}


def _answer(status, **extra) -> dict:
    return {"status": status, "reason_code": None, "reason": None, "pr_number": 7,
            "pr_url": "https://github.com/octo/demo/pull/7", **extra}


@pytest.mark.parametrize("worktree", ["/wt", NASTY_PATH], ids=["plain", "special-characters"])
def test_delivery_dispatch_writes_the_description_file_and_runs_the_step_once(worktree):
    # covers: BO-4500c-5-i
    # angle: criterion
    """The one dispatch has the description written to a file and runs open_pr.py once, every path quoted."""
    out = B.deliver(B.envelope(B.OPENED), worktree=worktree)
    prompt = B.the_prompt(out)
    assert [c["agentType"] for c in out["calls"]] == ["pull-request"], out["calls"]
    lines = B.step_lines(prompt)
    assert len(lines) == 1, f"every line naming the step is one run; it must be run exactly once: {lines}"
    command = lines[0]
    assert STEP_COMMAND in command, f"the step path must be quoted too: {command}"
    for option in ("--workspace", "--title-file", "--body-file"):
        value = B.option_value(command, option)
        assert value is not None and value.startswith('"') and value.endswith('"'), (option, command)
    # the shell gives the step exactly the workspace path back, whatever characters it holds
    assert B.parsed_option(command, "--workspace") == worktree, command
    title, body = B.composed_texts(prompt)
    assert "AC authoring session approved" in title and "BO-9999-a" in body and "high" in body
    assert re.search(r"temporary|outside the (?:tracked|work)|scratch", prompt, re.I), "files must live outside the tree"
    assert re.search(r"unchanged|verbatim|as[- ]is", prompt, re.I), "the answer must be relayed unchanged"


def test_step_path_placeholder_survives_quoting_and_stays_one_argument_when_injected():
    # covers: BO-4500c-5-i
    # angle: discrimination
    """The build fills `{{config.output_root}}`; inside the quotes it stays one argument even with a space."""
    command = B.step_lines(B.the_prompt(B.deliver(B.envelope(B.OPENED))))[0]
    assert "{{config.output_root}}" in command, "the placeholder must stay intact for the build to fill"
    filled = inject_config(command, {"output_root": "/opt/my install"})
    assert "{{" not in filled, filled
    assert B.decode_command(filled)[:2] == ["python3", "/opt/my install/scripts/open_pr.py"], filled


def test_prompt_keeps_the_relay_and_do_not_retry_instruction():
    # covers: BO-4500c-5-i
    # angle: discrimination
    """The agent is told to relay the answer and not to retry or work around a refused or failed one."""
    prompt = B.the_prompt(B.deliver(B.envelope(B.OPENED)))
    assert re.search(r"do not retry", prompt, re.I), "the do-not-retry instruction is gone"
    assert re.search(r"work\s+around", prompt, re.I), "the do-not-work-around instruction is gone"
    assert re.search(r"refused or failed", prompt, re.I), "the instruction must name the refused/failed answers"


def test_delivery_dispatch_carries_no_account_switch_push_heredoc_or_inline_body():
    # covers: BO-4500c-5-i
    # angle: discrimination
    """The captured prompt holds none of the old recipe, and (control) does run the step."""
    prompt = B.the_prompt(B.deliver(B.envelope(B.OPENED)))
    assert B.STEP in prompt, "control: the dispatch must run the shared step"
    forbidden = {
        "account switch or auth": r"\bgh\s+auth\b|auth\s+switch",
        "account name or user option": r"urlmonitor|--user\b|(?<!\S)-u[ =]\s*\S+",
        "push command": r"\bgit\b[^\n]*\bpush\b|\bpush\s+--set-upstream",
        "heredoc": r"<<-?\s*['\"]?\w+|PREOF",
        "inline body": r"-f\s+body=|\bbody=|--body(?!-file)\b|\bgh\s+pr\s+create\b|\bgh\s+api\b",
        "continue anyway": r"continue anyway",
    }
    hits = {name: re.findall(pat, prompt, re.I) for name, pat in forbidden.items() if re.search(pat, prompt, re.I)}
    assert not hits, hits


def test_plan_feature_source_names_no_personal_account_and_no_account_switch():
    # covers: BO-4500c-5-i
    # angle: real_artifact
    """The whole route file, not only the delivery prompt, holds neither the account name nor `gh auth switch`."""
    source = B.PLAN_FEATURE.read_text(encoding="utf-8")
    assert "urlmonitor" not in source.lower(), "a personal account name is back in plan-feature.js"
    assert not re.search(r"gh\s+auth\s+switch", source), "an account switch is back in plan-feature.js"


@pytest.mark.parametrize("envelope_status", ["ok", "blocker"])
@pytest.mark.parametrize("answer", [B.OPENED, B.REUSED], ids=["opened", "reused"])
def test_opened_or_reused_answer_is_reported_delivered_with_number_and_url(answer, envelope_status):
    # covers: BO-4500c-5-i
    # angle: criterion
    """opened (61) and reused (42) are delivered with pr_number and pr_url, whatever the envelope status says."""
    res = B.deliver(B.envelope(answer, status=envelope_status))["res"]
    assert res["status"] == "ok", res
    assert res.get("pr_number") == answer["pr_number"], res
    assert res.get("pr_url") == answer["pr_url"], res


@pytest.mark.parametrize("answer", [B.REFUSED, B.FAILED], ids=["refused", "failed"])
@pytest.mark.parametrize("envelope_status", ["ok", "blocker"])
def test_refused_or_failed_answer_is_reported_not_delivered_with_its_fields(answer, envelope_status):
    # covers: BO-4500c-5-i
    # angle: criterion
    """refused / failed, even inside an envelope claiming ok, give status error naming status, reason_code, reason."""
    res = B.deliver(B.envelope(answer, status=envelope_status))["res"]
    assert res["status"] == "error", res
    assert not res.get("pr_url"), res
    message = res.get("message", "")
    for key in ("status", "reason_code", "reason"):
        assert answer[key] in message, (key, message)


@pytest.mark.parametrize("status", ["ok", "success", "OPENED", "Reused", "merged", "created", "opened "])
def test_no_status_other_than_opened_or_reused_is_delivered(status):
    # covers: BO-4500c-5-i
    # angle: discrimination
    """Delivery is an allow-list: any status but exactly opened / reused is not delivered and carries no pr_url."""
    res = B.deliver(B.envelope(_answer(status)))["res"]
    assert res["status"] == "error", res
    assert not res.get("pr_url") and not res.get("pr_number"), res
    assert status in res.get("message", ""), res


@pytest.mark.parametrize("answer", [
    {"status": "refused", "reason_code": None, "reason": None, "pr_number": None, "pr_url": None},
    {"status": "refused", "pr_number": None, "pr_url": None},
], ids=["null-fields", "absent-fields"])
def test_refused_answer_without_reason_names_refused_and_no_stray_text(answer):
    # covers: BO-4500c-5-i
    # angle: discrimination
    """A refused answer with no reason_code and no reason: the message names refused, no `()`, `None`, `null`."""
    res = B.deliver(B.envelope(answer))["res"]
    assert res["status"] == "error" and not res.get("pr_url"), res
    message = res["message"]
    assert "refused" in message, message
    for stray in ("()", "None", "null", "undefined", ": )"):
        assert stray not in message, (stray, message)


@pytest.mark.parametrize("reply", [
    "I pushed the branch and it looks fine, verify the PR manually",
    {"status": "ok"},
    {"status": "ok", "review_answer": "this is not json"},
    {"status": "ok", "message": "PR opened", "pr_url": "https://github.com/octo/demo/pull/9"},
    {"status": "ok", "review_answer": {"reason": "no status field"}},
], ids=["garbage", "no-review-answer", "answer-not-json", "old-shape", "answer-without-status"])
def test_unreadable_reply_is_never_reported_as_delivered(reply):
    # covers: BO-4500c-5-i
    # angle: discrimination
    """A reply that cannot be read as the step's answer is never delivered (the old status-ok branch is gone)."""
    res = B.deliver(reply)["res"]
    assert res["status"] != "ok", res
    assert res["status"] == "error", res
    assert not res.get("pr_url"), res
    assert "verify PR manually" not in res.get("message", ""), res


def test_blocker_envelope_message_is_kept_when_there_is_no_readable_answer():
    # covers: BO-4500c-5-i
    # angle: discrimination
    """The agent's blocker message (why the step could not be run) reaches the not-delivered report."""
    why = "open_pr.py: command not found on this machine"
    res = B.deliver({"status": "blocker", "message": why})["res"]
    assert res["status"] == "error" and not res.get("pr_url"), res
    assert why in res["message"], res


def test_migration_adds_no_shell_runner_dispatch_or_shared_block():
    # covers: BO-4500c-5-i
    # angle: criterion
    """Exactly one pull-request dispatch that runs the step, no shell-runner dispatch, no new shared block."""
    out = B.deliver(B.envelope(B.OPENED))
    assert [(c["label"], c["agentType"]) for c in out["calls"]] == [("deliver-authoring-branch", "pull-request")]
    assert B.STEP in out["calls"][0]["prompt"], "the one dispatch must run the shared step"
    assert not any("runner" in c["agentType"] for c in out["calls"]), out["calls"]
    current = B.shared_block_names(B.PLAN_FEATURE.read_text(encoding="utf-8"))
    registry = B.shared_block_registry()
    assert current <= registry, f"blocks the package does not register: {current - registry}"
    assert current == EXPECTED_BLOCKS, f"plan-feature.js gained or lost a shared block: {current ^ EXPECTED_BLOCKS}"


def test_runnable_argv_passes_every_token_of_the_dispatched_command_through(tmp_path):
    # covers: BO-4500c-5-i
    # angle: discrimination
    """The helper that feeds the real parser drops nothing: an extra option and its value reach the argv."""
    prompt = B.the_prompt(B.deliver(B.envelope(B.OPENED)))
    command = B.step_lines(prompt)[0]
    prompt = prompt.replace(command, command + ' --bogus-option "keep me" --flag')
    argv = B.runnable_argv(prompt, tmp_path / "install", tmp_path / "t.txt", tmp_path / "b.md")
    assert argv[argv.index("--bogus-option") + 1] == "keep me" and argv[-1] == "--flag", argv
    assert argv[1] == str(tmp_path / "install" / "scripts" / "open_pr.py"), argv
    assert argv[argv.index("--workspace") + 1] == "/wt", argv


@pytest.mark.parametrize("name", ["w", NASTY_NAME], ids=["plain", "special-characters"])
def test_plan_feature_delivery_instruction_runs_the_real_step_and_the_ki_site_is_closed(tmp_path, name):
    # covers: BO-4500c-5-i
    # angle: real_artifact
    """The command from the captured dispatch, run with real argv, creates the review with the composed text."""
    world = B.R.rich_world(tmp_path, name)  # a stand-in gh that holds no named account
    prompt = B.the_prompt(B.deliver(B.envelope(B.OPENED), worktree=str(world.workspace)))
    title, body = B.composed_texts(prompt)
    script = B.R.S.copy_step_layout(tmp_path / "install")
    title_file = B.R.write(tmp_path / "title.txt", title + "\n")
    body_file = B.R.write(tmp_path / "body.md", body)
    command = B.step_lines(prompt)[0]
    assert B.parsed_option(command, "--workspace") == str(world.workspace), command
    argv = B.runnable_argv(prompt, script.parent.parent, title_file, body_file)
    done = world.run(argv=argv)
    answer = B.R.S.answer_of(done)
    assert done.returncode == 0 and answer["status"] == "opened", (answer, done.stderr[-300:])
    review = B.R.published(world)
    assert review["title"] == title and review["body"] == body, review
    assert world.bare.exists() and world.state()["created"][0]["headRefName"] in world.origin_refs()
    kinds = world.kinds()
    assert "switch" not in kinds and kinds.count("create") == 1, kinds


@pytest.mark.parametrize("name", ["w", NASTY_NAME], ids=["plain", "special-characters"])
def test_plan_feature_delivery_path_reaches_the_step_with_a_runnable_command(tmp_path, name):
    # covers: BO-4500c-5-i
    # angle: reachability
    """The dispatched command is accepted by the real parser, answers opened, and its answer is consumed by the route."""
    world = B.R.rich_world(tmp_path, name)
    prompt = B.the_prompt(B.deliver(B.envelope(B.OPENED), worktree=str(world.workspace)))
    script = B.R.S.copy_step_layout(tmp_path / "install")
    title_file = B.R.write(tmp_path / "title.txt", "chore(ac): demo\n")
    body_file = B.R.write(tmp_path / "body.md", "## Summary\n\nbody\n")
    done = world.run(argv=B.runnable_argv(prompt, script.parent.parent, title_file, body_file))
    answer = B.R.S.answer_of(done)
    assert done.returncode == 0 and answer["status"] == "opened", (answer, done.stderr[-300:])
    # consumed in control flow: the route reads exactly this answer and reports delivery with its number and url
    res = B.deliver(B.envelope(answer), worktree=str(world.workspace))["res"]
    assert res["status"] == "ok" and res["pr_number"] == answer["pr_number"] and res["pr_url"] == answer["pr_url"], res
