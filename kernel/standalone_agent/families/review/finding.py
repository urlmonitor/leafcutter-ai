"""
MODULE: kernel.standalone_agent.families.review.finding
GOAL: Read at which file and line a finding of a review verdict points.
BUSINESS CONTEXT: DK-700a-5 / DK-900b-1-xviii. Every finding starts with <path>:<line>. The
    reviewer's check holds a verdict to it, and a build run sends the finding back to that file's
    author.
ARCHITECTURE: Pure functions without imports of this package, so that the build run can load them
    without the reviewer.
"""

# criterion: DK-900b-1-xviii
from __future__ import annotations

from collections.abc import Iterable
import re
from typing import NamedTuple

_LEAD = re.compile(r"^\s*(?:[-*]\s+)?(?:\[[A-Za-z]+-\d+\]\s*)?[`*]*")
_PATH = re.compile(r"([^\s:]+):\d")
_LINE = re.compile(r":(\d+)(?:-\d+)?[`*]*")


class Spot(NamedTuple):
    """Where a finding points, and what it says after that."""

    path: str
    line: int
    text: str


def spot(finding: str, paths: Iterable[str]) -> Spot | None:
    """Return the spot of a finding that starts with a line of one of these paths, else None."""
    rest = _LEAD.sub("", finding, count=1)
    for path in sorted(paths, key=len, reverse=True):
        found = _LINE.match(rest, len(path)) if rest.startswith(path) else None
        if found:
            return Spot(path, int(found.group(1)), rest[found.end():])
    return None


def leading_path(finding: str) -> str:
    """Return the path a finding starts with, known or not; "" when it starts with none."""
    found = _PATH.match(_LEAD.sub("", finding, count=1))
    return found.group(1) if found else ""


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-01 [python-coder]: Taken out of reviewer.py, unchanged, because a build run reads the
#   file of a finding too. (#DK-900b-1-xviii)
# - 2027-01-02 [python-coder]: The path of a finding on a file nobody listed. (#DK-900b-1-xix)
# ====================================================================
