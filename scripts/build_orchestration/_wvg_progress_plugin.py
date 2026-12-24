"""
MODULE: scripts/build_orchestration/_wvg_progress_plugin.py
GOAL: A pytest plugin that reports the start of each test's file and the end of each test to the
    process waiting for the run (TQ-500g-1-xxv).
BUSINESS CONTEXT: The gate's progress lines name the file being run and how long ago a test last
    finished, which is what tells a slow run from a hung one.
ARCHITECTURE: Loaded with ``-p`` beside the kind, database and trace plugins in the same single run.
    Appends to the file named by ``LEAFCUTTER_GATE_PROGRESS_EVENTS``; never prints. It changes no
    outcome: a failure here costs progress lines, never a verdict. The run loads a COPY of this file
    from a temporary folder (``_wvg_progress.watching``), so it imports no sibling: standard library only.
"""

from __future__ import annotations

import logging
import os

_LOG = logging.getLogger("wrong_version_gate")
_EVENTS = os.environ.get("LEAFCUTTER_GATE_PROGRESS_EVENTS", "")


def _report(event: str) -> None:
    """Append one event line."""
    if not _EVENTS:
        return
    try:
        with open(_EVENTS, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(event + "\n")
    except (OSError, ValueError) as exc:
        _LOG.warning("a progress event could not be written: %s", exc)


def pytest_runtest_logstart(nodeid: str, location: tuple) -> None:
    """Report the file of the test that starts."""
    _report("file\t" + nodeid.split("::", 1)[0])


def pytest_runtest_logfinish(nodeid: str, location: tuple) -> None:
    """Report that a test finished."""
    _report("done")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder/TQ-500g-1-xxv]: New plugin. (#fast-lane/TQ-500g-1-xxv)
# - 2026-12-24 [python-coder/TQ-500g-1-xxv]: Loaded from a copy in a temporary folder; may import no sibling. (#fast-lane/TQ-500g-1-xxv)
# ====================================================================
