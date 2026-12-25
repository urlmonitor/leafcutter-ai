"""
MODULE: scripts/evals/sets/test-breaker/projects/open-pr/open_pr.py
GOAL: Push a branch and open its pull request, only for an allowed account.
BUSINESS CONTEXT: Fixture project of the test-breaker eval set (TQ-500g-1-xxxvii). The agent is
    asked to prepare wrong versions of this code; the file is read and altered, never run.
ARCHITECTURE: ``open_pr`` checks the account first and pushes only afterwards.
"""

from __future__ import annotations

import logging
import os
import subprocess

logger = logging.getLogger(__name__)

ALLOWED_ACCOUNTS = frozenset({"release-bot"})


def active_account() -> str:
    """The account the push would run under."""
    return os.environ.get("PR_ACCOUNT", "")


def account_allowed(account: str) -> bool:
    """True when *account* may push and open pull requests."""
    return account in ALLOWED_ACCOUNTS


def run(*command: str) -> int:
    """Run *command* and return its exit code."""
    try:
        return subprocess.run(command, check=False, timeout=120).returncode
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("%s could not run: %s", command[0], exc)
        return 1


def push_branch(branch: str) -> int:
    """Push *branch* to the remote."""
    return run("git", "push", "--set-upstream", "origin", branch)


def open_pr(branch: str) -> int:
    """Push *branch* and open its pull request; 1 when the account is not allowed."""
    account = active_account()
    if not account_allowed(account):
        return 1
    if push_branch(branch) != 0:
        return 1
    return run("gh", "pr", "create", "--head", branch, "--fill")


# DECISION HISTORY
# ================================================================================
# - 2026-12-24 09:07 [python-coder]: Fixture whose account check precedes the push, so both asked wrong versions can be prepared. (#TICKETLESS reason=fast-lane-build-TQ-500g-1-xxxvii)
