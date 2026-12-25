#!/usr/bin/env python3
"""
MODULE: open_pr_session
GOAL: The per-call state of the shared review step (open_pr.py) and the one way it runs a child
    process (git, gh, ssh): cleaned environment, shared deadline, failure answers carrying the
    failing call's verbatim output.
BUSINESS CONTEXT: BO-4500c-1 / BO-4500c-2-i. Every child runs without the token variables the
    contract lists, so a stale token can never override the account the step settled.
ARCHITECTURE: Stdlib only. Split out of open_pr.py so the review look-up/creation module
    (open_pr_review.py) and the step share one Session without importing each other.
    Failures are raised as StepError (open_pr_config.py).

DECISION HISTORY:
  - 2026-12-22 [python-coder/BO-4500c-4]: Moved out of open_pr.py (file-size limit) unchanged,
    plus Session.pause() for the spaced re-reads of the review look-up.
  - 2026-12-22 [python-coder/BO-4500c-1-i, -1-iii]: Children start in their own process group and
    are killed with it at the step's one deadline (step_timed_out); gh prompting is disabled and a
    failed child whose output holds an awaited_input_marker is step_awaited_input; json_out can
    check the shape it asked for (step_gh_output_unreadable).
  - 2026-12-25 [python-coder/DK-900b-1]: Session keeps the commit --expect-head named.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from open_pr_config import StepError

logger = logging.getLogger("open_pr")


class Session:
    """One call's state: contract, per-child environment, deadline and what is known so far."""

    def __init__(self, contract: dict, environ: dict[str, str]) -> None:
        self.contract = contract
        cleared = set(contract["cleared_environment_variables"])
        self.env = {k: v for k, v in environ.items() if k not in cleared}
        self.env["GIT_TERMINAL_PROMPT"] = "0"  # a would-be question ends the child instead of waiting
        self.env["GH_PROMPT_DISABLED"] = "1"
        self.deadline = time.monotonic() + float(contract["step_time_limit_seconds"])
        self.workspace = Path.cwd()
        self.head = self.base = self.account = self.expect_head = None
        self.host = self.slug = None

    def run(self, tool: str, args: list[str]) -> subprocess.CompletedProcess:
        """Run one child in the workspace under the cleaned environment; never raises on exit status.

        A child that fails with one of the contract's awaited_input_markers in its output is
        failed + step_awaited_input; one still running at the step's deadline is killed with its
        whole process group and is failed + step_timed_out.
        """
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise StepError("failed", "step_timed_out", "the step's time limit was reached")
        try:
            proc = self._spawn_and_wait(tool, args, remaining)
        except OSError as exc:
            logger.warning("cannot run %s: %s", tool, exc)
            code = "step_gh_unavailable" if tool == "gh" else "step_git_unavailable"
            raise StepError("failed", code, f"cannot run {tool}: {exc}") from exc
        if proc.returncode != 0 and self._asked(proc):
            logger.warning("%s would have asked a person", tool)
            raise StepError("failed", "step_awaited_input", f"{tool} asked for input and no person can answer",
                            detail(tool, args, proc))
        return proc

    def _asked(self, proc: subprocess.CompletedProcess) -> bool:
        """True when the child's output holds one of the contract's awaited_input_markers."""
        output = (proc.stdout + proc.stderr).lower()
        return any(marker.lower() in output for marker in self.contract["awaited_input_markers"])

    def _spawn_and_wait(self, tool: str, args: list[str], remaining: float) -> subprocess.CompletedProcess:
        """Start the child in its own process group, stdin closed; wait at most *remaining* seconds."""
        # CREATE_NEW_PROCESS_GROUP exists only on Windows, so it is looked up rather than named.
        group = ({"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)} if os.name == "nt"
                 else {"start_new_session": True})
        try:
            child = subprocess.Popen([tool, *args], cwd=self.workspace, env=self.env, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                     errors="replace", **group)
        except OSError as exc:
            logger.warning("cannot start %s: %s", tool, exc)
            raise  # run() turns it into step_gh_unavailable / step_git_unavailable
        try:
            out, err = child.communicate(timeout=remaining)
        except subprocess.TimeoutExpired as exc:
            logger.warning("%s timed out: %s", tool, exc)
            _kill_group(child)
            raise StepError("failed", "step_timed_out", f"{tool} did not finish within the time limit") from exc
        return subprocess.CompletedProcess(child.args, child.returncode, out, err)

    def gh(self, args: list[str]) -> subprocess.CompletedProcess:
        """Run gh."""
        return self.run("gh", args)

    def pause(self, seconds: float) -> None:
        """Wait *seconds* (never past the step's deadline)."""
        time.sleep(max(0.0, min(seconds, self.deadline - time.monotonic())))


def _kill_group(child: subprocess.Popen) -> None:
    """End *child* and everything it started (its process group), then reap it; bounded, never raises."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(child.pid)], capture_output=True, check=False,
                           timeout=5)
        else:
            os.killpg(child.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("cannot kill process group of %s: %s", child.pid, exc)
        child.kill()
    try:
        child.communicate(timeout=5)
    except subprocess.TimeoutExpired as exc:
        logger.warning("child %s still holds its pipes after the kill: %s", child.pid, exc)


def detail(tool: str, args: list[str], proc: subprocess.CompletedProcess) -> str:
    """The failing call introduced by its command, its error output verbatim."""
    output = proc.stderr if proc.stderr.strip() else proc.stdout
    return f"$ {tool} {' '.join(args)}\n{output}"


def fail(code: str, reason: str, tool: str, args: list[str], proc: subprocess.CompletedProcess) -> StepError:
    """A failed answer's error carrying the call's verbatim output."""
    logger.warning("%s: %s", code, reason)
    return StepError("failed", code, reason, detail(tool, args, proc))


def json_out(session: Session, args: list[str], code: str, reason: str,
             shape: Callable[[object], bool] | None = None) -> object:
    """Run gh and parse its stdout as JSON; a non-zero exit is failed + *code*.

    Exit 0 with output that is not one complete JSON document (or, when *shape* is given, not the
    shape it accepts) is failed + step_gh_output_unreadable with the raw output in detail.
    """
    proc = session.gh(args)
    if proc.returncode != 0:
        raise fail(code, reason, "gh", args, proc)
    try:
        data = json.loads(proc.stdout)
    except ValueError as exc:
        raise fail("step_gh_output_unreadable", f"gh printed unreadable output: {exc}", "gh", args, proc) from exc
    if shape is not None and not shape(data):
        raise fail("step_gh_output_unreadable", "gh printed JSON that is not the shape asked for", "gh", args, proc)
    return data
