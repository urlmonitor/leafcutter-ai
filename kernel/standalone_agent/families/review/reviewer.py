"""
MODULE: kernel.standalone_agent.families.review.reviewer
GOAL: The pr-reviewer: what it is sent, what its verdict may say and the offline stand-in.
BUSINESS CONTEXT: DK-700a-5. The reviewer judges one requirement against the whole change.
    A changed file it may not see refuses the run instead of being left out, every finding
    points to a line of the diff, and an offline run claims no verdict.
ARCHITECTURE: One gather / check / stand-in / recheck set, listed in family.STAGES. It sends
    the requirement record, the diff and the full text of the modified files. A new file's
    whole text is its diff, so it is not sent twice. A binary or non-UTF-8 file appears in the
    diff only and is named as not supplied. Over the caller's allowance, the full texts are
    left out one at a time, largest first, and named; the diff is never cut.
"""

from __future__ import annotations

from dataclasses import replace
import logging
import re
from typing import Any

from kernel.standalone_agent.errors import fail_admission, fail_output_rejected
from kernel.standalone_agent.families.planning.case import Gathering, PlanningCase
from kernel.standalone_agent.families.review import change, common

logger = logging.getLogger(__name__)

NOTE = """
This is a standalone review: no sub-reviewer, research agent or second opinion is available,
and you see the requirement, the diff and the changed files only. "files" holds the full text
of modified files; a new file's full text is its part of the diff. A file listed in
"files_diff_only" was too large to send whole: judge it from the diff. Write every finding as one
string that starts with <path>:<line> and then says what is wrong. The path is a changed file
and the line lies inside one of its diff hunks (new side; old side for a deleted file). If you
cannot judge the change, set verdict_obtained to false, give the reason in message and list no
findings.
"""
_LEAD = re.compile(r"^\s*(?:[-*]\s+)?(?:\[[A-Za-z]+-\d+\]\s*)?[`*]*")
_LINE = re.compile(r":(\d+)(?:-\d+)?[`*]*")
_FINDING_KEYS = ("high_findings", "medium_findings")
#: Statuses whose diff already holds the whole file.
_NEW = frozenset({change.UNTRACKED, "A"})


def gather_review(gathering: Gathering) -> PlanningCase:
    """The requirement, the change since the merge base and the changed files."""
    sources, inputs = gathering.sources, gathering.inputs
    record = common.requirement(gathering, inputs["ac"], "ac")
    start = change.merge_base(sources.workspace, inputs["base"])
    paths = change.changed_paths(sources.workspace, start)
    if not paths:
        fail_admission(f"No change against base '{inputs['base']}': there is no diff to review")
    for path in paths:
        common.check_sendable(gathering, path, "changed file")
    diffs = change.file_diffs(sources.workspace, start, paths)
    files, withheld = _contents(gathering, paths)
    diff = "".join(item.text for item in diffs.values())
    size = len(diff) + sum(map(len, files.values()))
    if size > common.SENT_CHARS:
        fail_admission(f"The change is larger than {common.SENT_CHARS} characters "
                       f"({size}); not reviewed")
    if withheld:
        logger.warning("Shown to the reviewer in the diff only: %s", ", ".join(withheld))
    evidence = {"requirement": record, "base": inputs["base"], "merge_base": start,
                "changed_files": paths, "diff": diff, "files": files,
                "files_not_supplied": withheld, "files_diff_only": []}
    facts = {"base": inputs["base"], "start": start, "diffs": diffs,
             "workspace": sources.workspace}
    return PlanningCase(evidence, facts, shrink=shrink_review)


def shrink_review(case: PlanningCase) -> PlanningCase | None:
    """Leave out the full text of the largest file still sent whole and name it.

    Args:
        case: The case whose prompt is over the allowance.

    Returns:
        PlanningCase | None: The smaller case (of equal sizes, the first path is left out),
            or None when only the diff is left.
    """
    files = case.evidence["files"]
    if not files:
        return None
    largest = max(sorted(files), key=lambda path: len(files[path].encode("utf-8")))
    logger.warning("Over the allowance, so shown to the reviewer in the diff only: %s", largest)
    evidence = {
        **case.evidence,
        "files": {path: text for path, text in files.items() if path != largest},
        "files_diff_only": sorted([*case.evidence["files_diff_only"], largest]),
    }
    return replace(case, evidence=evidence)


def _contents(gathering: Gathering, paths: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """The text of each modified file, and the changed files that are not text."""
    files: dict[str, str] = {}
    withheld = []
    for path, status in paths.items():
        if common.is_text(gathering, path):
            if status not in _NEW:
                files[path] = gathering.sources.read(path, "changed file")
        elif status != change.DELETED:
            withheld.append(path)
    return files, withheld


def _check_finding(diffs: dict[str, change.FileDiff], finding: str) -> None:
    """One finding starts at a line of the diff and says something about it."""
    rest = _LEAD.sub("", finding, count=1)
    for path in sorted(diffs, key=len, reverse=True):
        found = _LINE.match(rest, len(path)) if rest.startswith(path) else None
        if found:
            break
    else:
        fail_output_rejected(
            f"A finding does not start with a file:line of the diff: {finding[:200]!r}")
    at = f"{path}:{found.group(1)}"
    if int(found.group(1)) not in diffs[path].lines:
        fail_output_rejected(f"A finding names a line that is not in the diff: {at}")
    if not rest[found.end():].strip(" \t.:-\u2013\u2014"):
        fail_output_rejected(f"A finding says nothing about {at}")


def check_review(admitted: Any, decision: dict[str, Any]) -> None:
    """The verdict is consistent and every finding points to a line of the diff.

    Raises:
        OutputRejectedError: Naming the finding or the missing reason.
    """
    findings = [item for key in _FINDING_KEYS for item in decision[key]]
    if not decision["verdict_obtained"]:
        if findings:
            fail_output_rejected("A run without a verdict may list no findings")
        if not decision["message"].strip():
            fail_output_rejected("A run without a verdict needs the reason in message")
    for finding in findings:
        _check_finding(admitted.detail.facts["diffs"], finding)


def recheck_review(admitted: Any) -> None:
    """Refuse when the change is no longer the one the reviewer was sent."""
    facts = admitted.detail.facts
    workspace, start = facts["workspace"], facts["start"]
    paths = change.changed_paths(workspace, start, fail_output_rejected)
    same = (change.merge_base(workspace, facts["base"], fail_output_rejected) == start
            and list(paths) == list(facts["diffs"])
            and change.file_diffs(workspace, start, paths, fail_output_rejected) == facts["diffs"])
    if not same:
        fail_output_rejected(
            "The change under review changed during the run; nothing was published")


def stand_in_review(case: PlanningCase) -> dict[str, Any]:
    """The offline answer: nothing was judged."""
    return {"verdict_obtained": False, "high_findings": [], "medium_findings": [],
            "low_suppressed_count": 0, "anomalies": [],
            "message": "Offline stand-in: no model judged this change."}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: New module. (#DK-700a-5)
# - 2026-12-25 [python-coder]: A new file's text is sent once, in the diff. (#DK-900b-2)
# - 2026-12-25 [python-coder]: A change over the allowance is sent with the largest files as
#   diff only, instead of not being reviewed. (#DK-900b-2)
# ====================================================================
