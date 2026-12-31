"""MODULE: knowledge.ask.freshness
GOAL: Say how the graph's project version relates to the local main line.
BUSINESS CONTEXT: The graph is refreshed after merges, so an answer may lag without looking wrong.
ARCHITECTURE: Local git only; it never fetches, and the wording says "local".
"""

from __future__ import annotations

import logging
from pathlib import Path
import subprocess

logger = logging.getLogger(__name__)
_MAIN = "refs/remotes/origin/main"
_GIT_SECONDS = 20


def _git(root: Path, *arguments: str) -> tuple[int, str]:
    """Run one read-only git command.

    Args:
        root: Directory inside the repository.
        arguments: Git arguments.

    Returns:
        tuple[int, str]: Exit code and trimmed output; code -1 when git could not run.
    """
    try:
        done = subprocess.run(
            ["git", "-C", str(root), *arguments], capture_output=True, text=True, timeout=_GIT_SECONDS
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        logger.warning("git could not be asked for the main line: %s", type(error).__name__)
        return -1, ""
    return done.returncode, done.stdout.strip()


def describe(root: Path, source_sha: str) -> str:
    """Compare the graph's version with the local copy of the main line.

    Args:
        root: Local checkout of the repository the graph was built from.
        source_sha: Commit the graph was built from.

    Returns:
        str: One phrase: same, OUTDATED by a number of commits, newer, or not comparable.
    """
    short = source_sha[:9]
    code, main = _git(root, "rev-parse", "--verify", "--quiet", _MAIN)
    if code != 0:
        return f"{short}, cannot be compared (no local origin/main here)"
    if main == source_sha:
        return f"{short}, same as local origin/main"
    if _git(root, "merge-base", "--is-ancestor", source_sha, main)[0] == 0:
        code, count = _git(root, "rev-list", "--count", f"{source_sha}..{main}")
        if code == 0:
            return f"{short}, OUTDATED: {count} commit{'' if count == '1' else 's'} behind local origin/main"
    elif _git(root, "merge-base", "--is-ancestor", main, source_sha)[0] == 0:
        return f"{short}, newer than local origin/main"
    return f"{short}, cannot be compared with local origin/main (git fetch may help)"


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-23 12:00 [main-session]: Compare with the local main line and never fetch. (#KM-400g-2)
