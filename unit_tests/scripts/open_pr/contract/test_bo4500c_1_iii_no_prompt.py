"""
MODULE: unit_tests/scripts/open_pr/contract/test_bo4500c_1_iii_no_prompt.py
GOAL: BO-4500c-1-iii - the step never asks a person and never waits: every child runs with standard
    input closed and prompting off, a failed child whose output holds a contract awaited_input_marker is
    failed + step_awaited_input with the question in detail, one deadline (step_time_limit_seconds)
    covers the whole call and ends a child that never replies together with its grandchildren
    (failed + step_timed_out), and no status path reads the step's own standard input.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the shared open_pr support modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "review"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_1_support as C  # noqa: E402
import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_4_support as F  # noqa: E402
import _bo4500c_support as S  # noqa: E402

LIMIT = 4  # seconds: the disposable contract's step_time_limit_seconds
SENTINEL = b"a person typed this\n"


def _asking_world(tmp_path: Path, name: str) -> tuple[S.World, Path]:
    """A world whose look-up asks a question (and records what it saw) instead of listing reviews."""
    record = tmp_path / f"{name}-asked.json"
    world = C.wrap_gh(C.rich(tmp_path, name), pr_list={"ask": C.QUESTION, "record": str(record)})
    return world, record


def test_a_would_ask_gh_call_ends_without_waiting(tmp_path):
    # covers: BO-4500c-1-iii
    # angle: criterion
    # catches: a child that inherits the step's open stdin or runs with prompting on: the stand-in would block.
    world, record = _asking_world(tmp_path, "ask")
    reader, writer = os.pipe()  # an open stdin nobody writes to or closes: reading it would never return
    try:
        done, seconds = C.run_with_stdin(world, reader, timeout=30)
    finally:
        os.close(writer)
        os.close(reader)
    assert seconds < 25, seconds
    seen = json.loads(record.read_text())
    assert seen == {"GH_PROMPT_DISABLED": "1", "GIT_TERMINAL_PROMPT": "0", "stdin": ""}, seen
    assert S.answer_of(done)["reason_code"] == "step_awaited_input"


def test_prompt_refusal_is_failed_awaited_input_with_the_question_in_detail(tmp_path):
    # covers: BO-4500c-1-iii
    # angle: criterion
    # catches: markers held in code, or the question lost: the contract's list alone decides the classification.
    world, _record = _asking_world(tmp_path, "classified")
    ans = S.run_answer(world)
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_awaited_input"), ans
    assert C.QUESTION in ans["detail"], ans
    assert T.gh_calls(world, "pr", "create") == [] and ans["pr_number"] is None
    unmarked_world, _r = _asking_world(tmp_path, "unmarked")
    other = S.answer_of(unmarked_world.run(script=F.fast_script(tmp_path, awaited_input_markers=["another text"])))
    assert (other["status"], other["reason_code"]) == ("failed", "step_probe_failed"), other
    assert C.QUESTION in other["detail"], other


REAL_LOGIN_TEXT = "To get started with GitHub CLI, please run:  gh auth login"


def test_marker_is_matched_whatever_the_capitals_of_the_output(tmp_path):
    # covers: BO-4500c-1-iii
    # angle: discrimination
    # catches: a case-sensitive match: the real gh text (capitals) and a shouted variant must both be recognised.
    for name, text in (("real", REAL_LOGIN_TEXT), ("shout", REAL_LOGIN_TEXT.upper()), ("quiet", REAL_LOGIN_TEXT.lower())):
        record = tmp_path / f"{name}.json"
        world = C.wrap_gh(C.rich(tmp_path, f"case-{name}"), pr_list={"ask": text, "record": str(record), "exit": 4})
        ans = S.run_answer(world)
        assert (ans["status"], ans["reason_code"]) == ("failed", "step_awaited_input"), (name, ans)
        assert text in ans["detail"], (name, ans)


def test_marker_in_a_successful_calls_output_is_not_a_question(tmp_path):
    # covers: BO-4500c-1-iii
    # angle: discrimination
    # catches: classifying by output alone: a call that exited 0 and merely prints marker text (e.g. a review body).
    printed = json.dumps({"defaultBranchRef": {"name": "main"}, "note": "could not prompt: quoted from a body"})
    world = C.wrap_gh(C.rich(tmp_path, "quoted"), repo_view={"print": printed})
    ans = S.run_answer(world)
    assert ans["status"] == "opened" and ans["reason_code"] is None, ans


def test_one_deadline_covers_the_whole_call_not_each_child(tmp_path):
    # covers: BO-4500c-1-iii
    # angle: discrimination
    # catches: a fresh time limit for every child: a slow early call must use up part of the one budget.
    limit, slow = 7, 5
    world = C.wrap_gh(C.rich(tmp_path, "budget"), repo_view={"delay": slow})
    C.hang_on_push(world)
    ans, seconds = C.timed_run(world, script=F.fast_script(tmp_path, step_time_limit_seconds=limit))
    assert ans["reason_code"] == "step_timed_out", ans
    assert seconds >= slow, f"the slow early call must have run: {seconds}"
    assert seconds < limit + 3, f"limit {limit} s for the whole call, early call {slow} s: took {seconds}"


def test_git_would_be_question_is_failed_awaited_input(tmp_path):
    # covers: BO-4500c-1-iii
    # angle: criterion
    # catches: markers applied to gh only: git's refusal to prompt for credentials must be recognised too.
    text = "fatal: could not read Username for 'https://github.com': terminal prompts disabled"
    world = C.rich(tmp_path, "gitask")
    C.fail_push(world, text, 128)
    ans = S.run_answer(world)
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_awaited_input"), ans
    assert text in ans["detail"], ans
    assert ans["detail"].startswith("$ git push"), ans


def test_child_that_never_replies_is_ended_and_answered_timed_out(tmp_path):
    # covers: BO-4500c-1-iii
    # angle: criterion
    # catches: a push that is waited for forever, or a timeout answered with another code.
    world = C.rich(tmp_path, "hang")
    C.hang_on_push(world)
    ans, _seconds = C.timed_run(world, script=F.fast_script(tmp_path, step_time_limit_seconds=LIMIT))
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_timed_out"), ans
    assert ans["pr_number"] is None and T.gh_calls(world, "pr", "create") == []


def test_whole_call_ends_within_the_limit_plus_ten_seconds_despite_a_grandchild(tmp_path):
    # covers: BO-4500c-1-iii
    # angle: criterion
    # catches: killing only the child: a grandchild holding the pipe keeps the call alive past the limit (and lives on).
    world = C.rich(tmp_path, "grandchild")
    pidfile = C.hang_on_push(world)
    ans, seconds = C.timed_run(world, script=F.fast_script(tmp_path, step_time_limit_seconds=LIMIT))
    assert ans["reason_code"] == "step_timed_out", ans
    assert seconds <= LIMIT + 10, seconds
    assert seconds >= LIMIT - 1, f"the limit is one deadline for the whole call, not shorter: {seconds}"
    assert not C.alive(int(pidfile.read_text())), "the grandchild of the killed child is still running"


def _status_worlds(tmp_path: Path) -> dict[str, S.World]:
    """One world per status: opened, reused, refused (protected branch), failed (look-up error)."""
    worlds = {"opened": C.rich(tmp_path, "s-opened"),
              "reused": C.rich(tmp_path, "s-reused", existing_prs=[T.review(42)]),
              "refused": C.rich(tmp_path, "s-refused"),
              "failed": C.rich(tmp_path, "s-failed", list_error="HTTP 502\n")}
    worlds["refused"].checkout("main")
    return worlds


def test_no_status_path_asks_a_person_or_reads_stdin(tmp_path):
    # covers: BO-4500c-1-iii
    # angle: criterion
    # catches: a step that reads its own stdin (a confirmation, an input() call) on any of its four ways out.
    for status, world in _status_worlds(tmp_path).items():
        reader, writer = os.pipe()
        os.write(writer, SENTINEL)
        try:
            done, _seconds = C.run_with_stdin(world, reader)
            os.set_blocking(reader, False)
            left = os.read(reader, 100)
        finally:
            os.close(writer)
            os.close(reader)
        assert left == SENTINEL, (status, left)  # nothing of it was read, by the step or by any child
        out = done.stdout.strip()
        obj, end = json.JSONDecoder().raw_decode(out)
        assert out[end:].strip() == "" and obj["status"] == status, (status, out)


def test_open_pr_cli_with_closed_stdin_is_reachable_and_never_prompts(tmp_path):
    # covers: BO-4500c-1-iii
    # angle: reachability
    # catches: a step that waits on a terminal: the real command, no tty, stdin closed, a would-ask gh.
    world, _record = _asking_world(tmp_path, "cli")
    done = world.run()  # stdin=DEVNULL, no terminal
    assert done.returncode == 1
    ans = json.loads(done.stdout)
    assert ans["status"] == "failed" and ans["reason_code"] == "step_awaited_input", ans
    assert done.stdout.count("\n") == 1, done.stdout
