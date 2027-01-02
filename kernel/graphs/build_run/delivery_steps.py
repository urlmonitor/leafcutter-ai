"""
MODULE: kernel.graphs.build_run.delivery_steps
GOAL: Deliver the built change: commit exactly the run's files, catch up with the default
    branch, push and open the pull request, then watch it until its checks have finished or it is merged.
BUSINESS CONTEXT: DK-900b-1. These steps never merge (only a person's answer does, see
    merge_question) and never report a success they did not have:
    each step reads the shared script's own answer.
ARCHITECTURE: commit_changes.py, sync_with_main.py (read by sync_with_main_answer.py),
    open_pr.py and the reading of the pull request (pr_watch). Branch and HEAD are checked before each. A commit or catch-up a killed
    process made is recognised by the run id and the merge parent instead of made again.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
import logging
from pathlib import Path
from typing import Any

from langgraph.types import interrupt

from kernel.graphs import runtime
from kernel.graphs.build_run import existing_test_runs, scripts
from kernel.graphs.build_run.request import StageStop
from kernel.graphs.build_run.state import BuildState, RunEnv
from kernel.graphs.pr_watch import pull_request, settings
from kernel.graphs.workspace_steps.tree import Ledger, git, git_result, head, status, write_bytes
from kernel.standalone_agent.families import profiles

logger = logging.getLogger(__name__)

_OPENED = ("opened", "reused")


def _ledger(env: RunEnv, state: BuildState) -> Ledger:
    return Ledger(env.run_dir, Path(state["workspace"]))


def _committed(root: Path, commit: str) -> set[str]:
    """The paths one commit changed against its first parent."""
    out = git(root, "diff", "--name-only", "-z", "--no-renames", f"{commit}^", commit, "--")
    return {name for name in out.split("\0") if name}


def _earlier_commit(env: RunEnv, ledger: Ledger, root: Path) -> str | None:
    """The commit an interrupted attempt of this run already made, if HEAD is it.

    The attempt may have ended before the ledger moved to that commit (HEAD's parent is the
    ledger's head) or after it (HEAD is the ledger's head); either way the commit names this run.
    """
    now = head(root)
    parent = git_result(root, "rev-parse", "--verify", "--quiet", f"{now}^").stdout.strip()
    made = (ledger.head() in (parent, now)
            and f"run-id: {env.run_id}" in git(root, "log", "-1", "--format=%B", now)
            and _committed(root, now) <= set(ledger.owned()))
    return now if made else None


def _message(env: RunEnv, state: BuildState) -> str:
    title = str(state["requirement"].get("title") or state["ac_id"])
    return (f"feat: build {state['ac_id']}\n\n{title}\n\n"
            f"Built by the build-feature run.\nrun-id: {env.run_id}\n")


def _make_commit(env: RunEnv, state: BuildState, ledger: Ledger) -> dict[str, Any]:
    """Call the shared commit step once with exactly the run's changed files."""
    node = "commit"
    root = Path(state["workspace"])
    ledger.verify(node)
    changed = status(root)
    paths = [name for name in ledger.owned() if name in changed]
    if not paths:
        raise StageStop(node, kind="step_answer", code="nothing_to_commit",
                        remedy="the run has no changed file to commit")
    message = env.work("commit-message.txt")
    write_bytes(message, _message(env, state).encode("utf-8"))
    done = scripts.call(env, node, scripts.COMMIT, [
        "--message-file", str(message), "--workspace", str(root), "--supervised",
        f"--run={env.run_id}", *paths], cwd=root)
    answer = done.answer if isinstance(done.answer, dict) else {}
    ledger.adopt([name for name in answer.get("autofixed") or [] if name in paths])
    if answer.get("status") != "committed":
        hook = f", hook {answer['hook_name']}" if answer.get("hook_name") else ""
        output = f" {answer['hook_output']}" if answer.get("hook_output") else ""
        raise StageStop(
            node, kind="step_answer", code=str(answer.get("reason_code") or "not_committed"),
            step_answer=done.stdout or done.stderr, remedy=(
                f"not committed ({answer.get('status') or 'no answer'}{hook}): "
                f"{answer.get('reason') or scripts.said(done)}{output}"))
    commit = head(root)
    parent = git_result(root, "rev-parse", "--verify", "--quiet", f"{commit}^").stdout.strip()
    if parent != ledger.head():
        raise StageStop(node, kind="workspace", code="head_moved", restartable=False, remedy=(
            f"someone else committed on the branch just before the run's commit {commit[:12]}; "
            "it was not pushed"))
    extra = sorted(_committed(root, commit) - set(paths))
    if extra:
        raise StageStop(node, kind="step_answer", code="commit_not_exact", restartable=False,
                        remedy=(f"the commit {commit[:12]} also holds {', '.join(extra)}, "
                                "which the run did not build; it was not pushed"))
    return answer


def commit(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: one commit holding what the run applied and generated, nothing else."""
    node = "commit"
    if runtime.completed_step(env.store, env.run_id, node) is not None:
        return {}
    ledger = _ledger(env, state)
    root = Path(state["workspace"])
    made = _earlier_commit(env, ledger, root)
    answer = {"status": "committed", "sha": made} if made else _make_commit(env, state, ledger)
    ledger.moved_to(head(root))
    ledger.adopt(ledger.owned())
    runtime.record_step(env.store, env.run_id, node, "code", output=answer)
    return {}


def _merged_by_catch_up(root: Path, before: str) -> bool:
    """Whether HEAD is the untouched merge of the default branch on top of the run's commit.

    For a merge found without the catch-up step's answer: its content must be what merging its
    two parents gives, so an amended (or hand-resolved) one is not taken over.
    """
    parents = git(root, "log", "-1", "--format=%P").split()
    if len(parents) != 2 or parents[0] != before:
        return False
    known = git_result(root, "rev-parse", "--verify", "--quiet", "origin/HEAD").returncode == 0
    if git_result(root, "merge-base", "--is-ancestor", parents[1],
                  "origin/HEAD" if known else "origin/main").returncode != 0:
        return False
    fresh = git_result(root, "merge-tree", "--write-tree", *parents)
    return (fresh.returncode == 0
            and fresh.stdout.split()[:1] == [git(root, "rev-parse", "HEAD^{tree}").strip()])


def _made_by_catch_up(root: Path, before: str, answer: Mapping[str, Any]) -> bool:
    """Whether HEAD is the run's commit with only the merges the catch-up step reports on top."""
    merge = answer.get("merge_sha")
    previous = before
    for made in answer.get("merge_commits") or ([merge] if merge else []):
        if git(root, "log", "-1", "--format=%P", made).split()[:1] != [previous]:
            return False
        previous = made
    return head(root) == previous


def catch_up_with_main(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: the shared catch-up; anything but a recognised success stops the run."""
    node = "catch_up_with_main"
    if runtime.completed_step(env.store, env.run_id, node) is not None:
        return {}
    ledger = _ledger(env, state)
    root = Path(state["workspace"])
    if _merged_by_catch_up(root, ledger.head()):
        ledger.moved_to(head(root))
    ledger.on_branch(node)
    done = scripts.call(env, node, scripts.SYNC, ["--workspace", str(root)], cwd=root)
    read = scripts.call(env, node, scripts.SYNC_ANSWER, [], cwd=root, stdin=done.stdout)
    verdict = scripts.answer_of(node, scripts.SYNC_ANSWER, read)
    if verdict.get("decision") != "continue":
        raise StageStop(node, kind="step_answer",
                        code=str(verdict.get("reason_code") or "catch_up_stopped"),
                        step_answer=done.stdout, remedy=(
                            f"catching up with the default branch stopped: "
                            f"{verdict.get('reason') or scripts.said(done)} "
                            f"{json.dumps(verdict.get('payload') or {})}. Nothing was pushed."))
    ours, now = ledger.head(), head(root)
    if not _made_by_catch_up(root, ours, done.answer):
        raise StageStop(node, kind="workspace", code="head_moved", remedy=(
            f"HEAD is {now[:12]}: someone else committed on the branch while the run caught "
            f"up (the run's commit is {ours[:12]}). Nothing was pushed."))
    ledger.moved_to(now)
    runtime.record_step(env.store, env.run_id, node, "code", output=done.answer)
    return {}


def _proof(env: RunEnv, state: BuildState) -> str:
    """What the run's checks showed, in one sentence."""
    if profiles.is_page(state["requirement"]):
        return ("The page check passed: the page changed, holds more than headings and template "
                "text, its relative links resolve and a maintained page or requirement links to "
                "it. A page has no tests, so none was written or run.")
    checked = [step.output for step in env.store.read_step_runs(env.run_id)
               if step.node_id == "wrong_version_check" and step.outcome == "completed"]
    applied = ((checked[-1] if checked else {}).get("verdict") or {}).get("applicable") is True
    runs = ("wrong-version runs passed" if applied
            else "no wrong version applied, so none was run")
    return f"Red gate and green gate passed; {runs}."


def _existing_lines(env: RunEnv) -> list[str]:
    """The lines about the existing tests of the last green gate that has them; none for a page."""
    seen = [found for step in env.store.read_step_runs(env.run_id)
            if step.node_id == "green_gate"
            and (found := (step.output or {}).get("existing_tests")) is not None]
    return ["", *existing_test_runs.in_words(seen[-1])] if seen else []


def _types_lines(env: RunEnv) -> list[str]:
    """The line that says why the last green gate did not check types; none when it did."""
    gates = [step.output or {} for step in env.store.read_step_runs(env.run_id)
             if step.node_id == "green_gate"]
    why = gates[-1].get("types_not_checked") if gates else None
    return ["", f"Types were not checked: {why}."] if why else []


def _body(env: RunEnv, state: BuildState) -> str:
    lines = [f"Build of {state['ac_id']} (run {env.run_id}).", "",
             _proof(env, state), *_existing_lines(env), *_types_lines(env), "", "Files:",
             *(f"- {name}" for name in state["changed_files"])]
    if state.get("ticked"):
        lines += ["", "Ticked off by the review (C: outcome, T: technical requirement, F: declared "
                  "file without a change):", *(f"- {item}" for item in state["ticked"])]
    if state.get("findings"):
        lines += ["", "Review findings of medium confidence:",
                  *(f"- {item}" for item in state["findings"])]
    if state.get("shortfalls"):
        lines += ["", state["shortfalls"]]
    return "\n".join(lines) + "\n"


def push(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: push the branch and open its pull request; this step never merges it."""
    node = "push"
    done_before = runtime.completed_step(env.store, env.run_id, node)
    if done_before is not None:
        return {**_pull_request_of(done_before.output),
                "pr_head": _ledger(env, state).head()}
    ledger = _ledger(env, state)
    ledger.on_branch(node)
    root = Path(state["workspace"])
    title, body = env.work("pr-title.txt"), env.work("pr-body.md")
    write_bytes(title, f"feat: build {state['ac_id']}".encode())
    write_bytes(body, _body(env, state).encode("utf-8"))
    done = scripts.call(env, node, scripts.OPEN_PR, [
        "--workspace", str(root), "--title-file", str(title), "--body-file", str(body),
        "--expect-head", ledger.head()], cwd=root)
    answer = done.answer if isinstance(done.answer, dict) else {}
    if done.exit_code != 0 or answer.get("status") not in _OPENED:
        raise StageStop(
            node, kind="step_answer", code=str(answer.get("reason_code") or "not_opened"),
            step_answer=done.stdout or done.stderr, remedy=(
                f"no pull request ({answer.get('status') or 'no answer'}): "
                f"{answer.get('reason') or scripts.said(done)}"))
    runtime.record_step(env.store, env.run_id, node, "code", output=answer)
    return {**_pull_request_of(answer), "pr_head": ledger.head()}


def _pull_request_of(answer: Mapping[str, Any] | None) -> dict[str, Any]:
    """The state keys of the pull request the review step answered."""
    return {name: answer[name] for name in ("pr_number", "pr_url")
            if answer and answer.get(name) is not None}


def pushed_pull_request(env: RunEnv, state: Mapping[str, Any]) -> Mapping[str, Any]:
    """The run's pull request from its state.

    A run checkpointed before the state held it is read once from the record of its push.
    """
    if "pr_url" in state:
        return state
    done = runtime.completed_step(env.store, env.run_id, "push")
    return _pull_request_of(done.output if done else None)


def watch_merge(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: wait for one notification, then ask GitHub how the pull request stands.

    The notification only wakes the run. An unreadable GitHub or an unconfirmed claim leaves
    the run waiting; only a merge GitHub confirms ends it, whatever the checks say. Once the
    required checks have finished, the state holds what the merge question asks about; that was
    read before the run took the notification up, so nothing is read again here.
    """
    event = dict(interrupt({"stage": "watch_merge"}))
    asks = event.pop("merge_facts", None)
    number = state.get("watches", 0) + 1
    runtime.record_step(env.store, env.run_id, "watch_merge", "code", attempt=number,
                        output=event)
    opened = pushed_pull_request(env, state)
    update = {"watches": number, "merged": False,
              **{name: opened[name] for name in ("pr_number", "pr_url") if name in opened}}
    if asks:
        return {**update, "merge_facts": asks}
    try:
        reader = pull_request.Reader(account=settings.delivery_account(env.install_root))
        found = reader.pull_request(pull_request.ref_of(opened.get("pr_url")))
    except pull_request.PullRequestUnreadable as exc:
        logger.warning("run %s keeps waiting, GitHub cannot be read: %s", env.run_id, exc)
        return update
    if found.state == "closed":
        raise StageStop("watch_merge", kind="step_answer", code="pull_request_closed",
                        restartable=False, remedy=(
                            f"pull request {found.number} was closed without a merge"))
    return {**update, "merged": found.state == "merged"}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 12:00 [python-coder]: Commit, catch-up, push and merge watch. (#DK-900b-1)
# - 2026-12-25 18:00 [python-coder]: A person's commit made during catch-up or push reached
#   the pull request. (#DK-900b-1)
# - 2026-12-26 09:00 [python-coder]: A commit made just before the run's own, or an amended
#   catch-up merge, reached the pull request. (#DK-900b-1)
# - 2026-12-26 [python-coder]: A notification only wakes the run; GitHub decides whether the
#   pull request is merged or closed. (#DK-900b-1-i)
# - 2026-12-26 [python-coder]: A commit the ledger already moved to is taken over too. (#DK-900f-2)
# - 2026-12-28 [python-coder]: Finished checks lead to the merge question. (#BO-4600i-1-vii)
# - 2026-12-28 [python-coder]: The pull request says what the done mark could not do.
#   (#ACD-600c-3)
# - 2026-12-30 [python-coder]: The pull request of a page names the page check. (#BO-3500e-3)
# - 2026-12-31 [python-coder]: The pull request names the existing tests that broke.
#   (#DK-900b-1-xii)
# - 2027-01-02 [python-coder]: The pull request shows the ticked lines, and that types were not
#   checked. (#DK-900b-1-xix) (#DK-900b-1-xx)
# ====================================================================
