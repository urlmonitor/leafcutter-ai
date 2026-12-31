"""
Git-reading primitives shared by the ADR collision guard and its helpers.

MODULE: _adr_git
GOAL: Hold the one subprocess wrapper (``run_git``) and the ``ReadFailure``
    marker exception used by check_adr_collision.py and _adr_merge_import.py,
    so both can import them without a circular dependency.
BUSINESS CONTEXT: ADR-029 Amendment 1 makes "could not read the decision-number
    sequence" a fail-closed condition. Every git read in the guard family must
    therefore raise the same ReadFailure type; defining it once here keeps the
    guard and its helpers on a single boundary.
ARCHITECTURE: Leaf module (stdlib only). Split out of check_adr_collision.py to
    keep that file from growing past the check-file-size limit.

DECISION HISTORY:
  - 2026-12-21 [python-coder/GE-122a-1-ii]: Created by moving ReadFailure and
    _run_git unchanged out of check_adr_collision.py. (#TICKETLESS reason=false-claim-on-merge-fix)
"""

from __future__ import annotations

import subprocess

_GIT_TIMEOUT_SECONDS = 30


class ReadFailure(Exception):
    """Raised when a required git read could not be completed.

    Marks the boundary ADR-029 Amendment 1 requires: a ReadFailure means the
    decision-number sequence was not established, so the caller must not
    report success. This is distinct from any exception raised after every
    read has already completed, which is a bug in this guard's own reporting
    and must stay fail-open.
    """


def run_git(*args: str, cwd: str | None = None) -> tuple[int, str, str]:
    """Run a git command and return (returncode, stdout, stderr).

    Args:
        args: Git command arguments (without the leading 'git').
        cwd: Working directory to run the command in.

    Returns:
        tuple[int, str, str]: Return code, stdout text, stderr text.

    Raises:
        ReadFailure: When git itself could not be invoked (binary missing,
            process could not be started, or the call timed out).
    """
    try:
        result = subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True, errors="surrogateescape",
            check=False,
            cwd=cwd,
            timeout=_GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ReadFailure(  # noqa: TRY003
            f"git unavailable while running 'git {' '.join(args)}': {exc}"
        ) from exc
    return result.returncode, result.stdout, result.stderr
