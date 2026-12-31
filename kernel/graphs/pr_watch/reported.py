"""
MODULE: kernel.graphs.pr_watch.reported
GOAL: How many of the required checks of a pull request's newest commit have finished.
BUSINESS CONTEXT: DK-900e-1-iii. The watching wakes a run when every required check has a
    result of any kind. That is wider than "satisfies the rule": a commit status never satisfies
    a rule bound to an app (pull_request.Reader.required_results), but once it is no longer
    pending that check has reported.
ARCHITECTURE: Judges what pull_request.Reader reads; makes no call of its own. A queued run
    that a newer finished run of the same name and app has overtaken is left out: GitHub can
    leave an old check suite queued for ever.
"""

from __future__ import annotations

from kernel.graphs.pr_watch import pull_request


def _has_reported(check: pull_request.RequiredCheck, reports: list[pull_request.Report]) -> bool:
    """Say whether one required check has finished, whatever its result."""
    named = [report for report in reports if report.name == check.name and (
        check.app_id is None or report.is_status or report.app_id == check.app_id)]
    finished: dict[int | None, int] = {}
    for report in named:
        if not report.is_status and report.result is not None:
            finished[report.app_id] = max(report.number, finished.get(report.app_id, 0))
    counting = [report for report in named
                if not (report.queued and report.number < finished.get(report.app_id, 0))]
    return bool(counting) and all(report.result is not None for report in counting)


def count(
    reader: pull_request.Reader, ref: pull_request.PullRequestRef, found: pull_request.PullRequest,
) -> tuple[int, int]:
    """Return (finished, required) over the names of the required checks; (0, 0) for none.

    Args:
        reader: The reading of this look.
        ref: The pull request.
        found: What GitHub says about it now.

    Raises:
        PullRequestUnreadable: If the names or the results cannot be read.
    """
    required = reader.required_checks(ref, found.base_branch)
    if not required:
        return 0, 0
    reports = reader.reports(ref, found.head_sha)
    names = {check.name for check in required}
    unfinished = {check.name for check in required if not _has_reported(check, reports)}
    return len(names - unfinished), len(names)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: What "has reported" means to the watching. (#DK-900e-1-iii)
# ====================================================================
