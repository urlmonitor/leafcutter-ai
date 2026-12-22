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
"""

from __future__ import annotations

import json
import logging
import subprocess
import time
from pathlib import Path

from open_pr_config import StepError

logger = logging.getLogger("open_pr")


class Session:
    """One call's state: contract, per-child environment, deadline and what is known so far."""

    def __init__(self, contract: dict, environ: dict[str, str]) -> None:
        self.contract = contract
        cleared = set(contract["cleared_environment_variables"])
        self.env = {k: v for k, v in environ.items() if k not in cleared}
        self.env["GIT_TERMINAL_PROMPT"] = "0"
        self.deadline = time.monotonic() + float(contract["step_time_limit_seconds"])
        self.workspace = Path.cwd()
        self.head = self.base = self.account = None
        self.host = self.slug = None

    def run(self, tool: str, args: list[str]) -> subprocess.CompletedProcess:
        """Run one child in the workspace under the cleaned environment; never raises on exit status."""
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise StepError("failed", "step_timed_out", "the step's time limit was reached")
        try:
            return subprocess.run([tool, *args], cwd=self.workspace, env=self.env, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                                  timeout=remaining, check=False)
        except subprocess.TimeoutExpired as exc:
            logger.warning("%s timed out: %s", tool, exc)
            raise StepError("failed", "step_timed_out", f"{tool} did not finish within the time limit") from exc
        except OSError as exc:
            logger.warning("cannot run %s: %s", tool, exc)
            code = "step_gh_unavailable" if tool == "gh" else "step_git_unavailable"
            raise StepError("failed", code, f"cannot run {tool}: {exc}") from exc

    def gh(self, args: list[str]) -> subprocess.CompletedProcess:
        """Run gh."""
        return self.run("gh", args)

    def pause(self, seconds: float) -> None:
        """Wait *seconds* (never past the step's deadline)."""
        time.sleep(max(0.0, min(seconds, self.deadline - time.monotonic())))


def detail(tool: str, args: list[str], proc: subprocess.CompletedProcess) -> str:
    """The failing call introduced by its command, its error output verbatim."""
    output = proc.stderr if proc.stderr.strip() else proc.stdout
    return f"$ {tool} {' '.join(args)}\n{output}"


def fail(code: str, reason: str, tool: str, args: list[str], proc: subprocess.CompletedProcess) -> StepError:
    """A failed answer's error carrying the call's verbatim output."""
    logger.warning("%s: %s", code, reason)
    return StepError("failed", code, reason, detail(tool, args, proc))


def json_out(session: Session, args: list[str], code: str, reason: str) -> object:
    """Run gh and parse its stdout as JSON; a non-zero exit or unparsable output is failed."""
    proc = session.gh(args)
    if proc.returncode != 0:
        raise fail(code, reason, "gh", args, proc)
    try:
        return json.loads(proc.stdout)
    except ValueError as exc:
        raise fail("step_gh_output_unreadable", f"gh printed unreadable output: {exc}", "gh", args, proc) from exc
