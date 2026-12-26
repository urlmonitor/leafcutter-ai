"""
MODULE: scripts/build_orchestration/_fcs_parents.py
GOAL: Ask the parent roll-up which parents a closable set would finish, and close exactly the
    parents of a persisted set after its tickets and criteria.
BUSINESS CONTEXT: ACD-600c-4, -4-i. Finalize names a parent in its merge question before anyone
    agrees and closes it only when the roll-up judges it closable again at closing time. Being on
    the approved list allows a parent to close; it does not prove it.
ARCHITECTURE: Stdlib. Runs scripts/ac_store/close_finished_parents.py as a subprocess and maps its
    answer onto set records; it holds no judgement of its own. A parent record is a record of kind
    'ac' with one more key, closes_with. A roll-up that cannot run is returned as a named error and
    never raised, so tickets and criteria are not held back by it.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import time
from pathlib import Path

from _fcs_records import AC_ROOT, ac_work_status_of

logger = logging.getLogger(__name__)

COMMAND = "close_finished_parents.py"
# The roll-up runs the children's tests. The agent that runs derive and close stops a command after
# 600 s, so the whole command ends before that and can still name the parents as not judged.
COMMAND_SECONDS = 540
_clock: dict[str, float] = {}


def start_clock() -> None:
    """Count COMMAND_SECONDS from now; the command line calls this once, at its start."""
    _clock["start"] = time.monotonic()


def _seconds_left() -> float:
    """What the roll-up may still use of COMMAND_SECONDS."""
    now = time.monotonic()
    return COMMAND_SECONDS - (now - _clock.get("start", now))


def _failed(cause: str) -> dict:
    """An answer with nothing judged, naming *cause*."""
    logger.warning("%s", cause)
    return {"closed": [], "would_close": [], "not_closed": [], "error": cause}


def _rollup(worktree: Path, scripts: Path, from_ids: list[str], extra: list[str]) -> dict:
    """The roll-up's answer for *from_ids*; ``error`` is set when it could not judge."""
    command = scripts / "ac_store" / COMMAND
    if not command.is_file():
        return _failed(f"{COMMAND} not found in {command.parent}")
    seconds = _seconds_left()
    if seconds <= 0:
        return _failed(f"{COMMAND} was not started: no time left of {COMMAND_SECONDS} s")
    argv = [sys.executable, str(command), "--ac-root", str(worktree / AC_ROOT),
            "--test-root", str(worktree), "--from", ",".join(from_ids), *extra]
    try:
        proc = subprocess.run(
            argv, cwd=worktree, capture_output=True, text=True, check=False, timeout=seconds,
        )
        answer = json.loads(proc.stdout)
    except subprocess.TimeoutExpired:
        return _failed(f"{COMMAND} did not finish within the {COMMAND_SECONDS} s of this command")
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return _failed(f"{COMMAND} gave no answer: {exc}")
    if answer.get("error"):
        logger.warning("%s failed: %s", COMMAND, answer["error"])
        answer["error"] = f"{COMMAND} failed: {answer['error']}"
    return answer


def _criteria(records: list[dict]) -> list[str]:
    """Ids of the criteria in *records* that are not parents."""
    return [r["id"] for r in records if r["kind"] == "ac" and "closes_with" not in r]


def forecast_parents(worktree: Path, records: list[dict]) -> tuple[list[dict], str | None]:
    """(parent records that would close with *records*, note when they could not be judged).

    Writes nothing: the roll-up is asked in its report-only form, with the command next to this file.
    """
    criteria = _criteria(records)
    if not criteria:
        return [], None
    answer = _rollup(worktree, Path(__file__).resolve().parents[1], criteria, ["--report-only"])
    if answer["error"]:
        return [], f"parents could not be judged: {answer['error']}"
    parents = [
        {"kind": "ac", "id": e["id"], "path": f"{AC_ROOT}/{e['path']}",
         "status": e["status"] or "todo", "closes_with": e["closes_with"]}
        for e in answer["would_close"]
        if e["id"] not in criteria
    ]
    return parents, None


def _parent_outcome(record: dict, answer: dict, closed: set[str]) -> tuple[str, str | None]:
    """(result, reason) of one listed parent from the closing roll-up's answer."""
    if record["id"] in closed:
        return "closed", None
    children = ", ".join(record["closes_with"])
    if answer["error"]:
        # A re-run of finalize skips a closure that is already committed, so say what closes it.
        later = f"close it later with {COMMAND} --from {children.replace(', ', ',')}"
        return "left_open", f"{answer['error']}; {later}"
    reasons = {e["id"]: e["reason"] for e in answer["not_closed"]}
    return "left_open", reasons.get(record["id"], f"open child: {children}")


def _written_before_the_failure(worktree: Path, parents: list[dict]) -> set[str]:
    """Ids of listed parents that read done now although the roll-up gave no full answer.

    It writes a parent only after proving it, so such a parent is closed and belongs in the commit.
    """
    found = set()
    for record in parents:
        try:
            text = (worktree / record["path"]).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            logger.warning("cannot read %s: %s", record["path"], exc)
            continue
        if record["status"] != "done" and ac_work_status_of(text) == "done":
            found.add(record["id"])
    return found


def close_parents(worktree: Path, scripts: Path, records: list[dict]) -> tuple[dict, dict]:
    """Close the parents of the set; (outcomes by (kind, path), extra reply keys).

    Started once whenever the set holds a criterion, also with no listed parent, so that every
    parent outside the list is reported in ``open_parents`` and none of them is written.
    """
    parents = [r for r in records if "closes_with" in r]
    criteria = _criteria(records)
    if not criteria:
        return {}, {"open_parents": []}
    listed = [r["id"] for r in parents]
    # A source criterion can itself be a parent of another one in the set; it is approved as well.
    answer = _rollup(worktree, scripts, criteria, ["--only", ",".join([*listed, *criteria])])
    closed = {e["id"] for e in answer["closed"]}
    if answer["error"]:
        closed |= _written_before_the_failure(worktree, parents)
    outcomes = {("ac", r["path"]): _parent_outcome(r, answer, closed) for r in parents}
    extra: dict = {"open_parents": [
        {"id": e["id"], "path": f"{AC_ROOT}/{e['path']}" if e["path"] else "",
         "reason_code": e["reason_code"], "reason": e["reason"], "children": e["children"]}
        for e in answer["not_closed"]
        if e["id"] not in listed
    ]}
    if answer["error"]:
        extra["rollup_error"] = answer["error"]
    return outcomes, extra


# DECISION HISTORY
# ================================================================================
# - 2026-12-24 22:00 [python-coder]: Created the parent forecast and closing calls for finalize. (#TICKETLESS reason=acd-600c-4-ac-driven-no-ticket-file)
# - 2026-12-24 23:30 [python-coder]: Review fix: the roll-up ends inside the runner's 600 s, and a parent it wrote before failing counts as closed. (#TICKETLESS reason=acd-600c-4-review-fix)
# - 2026-12-25 00:30 [python-coder]: Second review fix: a source criterion that is a parent may close too; a failure names the command for later. (#TICKETLESS reason=acd-600c-4-second-review-fix)
