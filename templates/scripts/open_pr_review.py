#!/usr/bin/env python3
"""
MODULE: open_pr_review
GOAL: The review half of the shared review step (open_pr.py): look the open review for the branch
    up, choose the one that belongs to this delivery, create one when there is none (command
    line first, REST only on the Enterprise Managed User denial) and confirm against observable
    state before "opened" or "reused" is answered.
BUSINESS CONTEXT: BO-4500c-4 (KI-BO-007 review half). A look-up that fails or prints something
    else is never read as "no review"; a creation reply is never evidence; a review another
    caller opened in the meantime is reused, not duplicated.
ARCHITECTURE: Stdlib only. Works on the Session of open_pr_session.py and raises StepError
    (open_pr_config.py); the step turns those into its one answer. Re-read count and spacing,
    and the two markers that identify the denial, come from config/open_pr_step.json.

DECISION HISTORY:
  - 2026-12-22 [python-coder/BO-4500c-4, -4-i .. -4-vi]: Created. Strict look-up validation
    (step_probe_failed), fork reviews ignored, base-matching choice among several reviews,
    re-look after a failed creation, remote branch compared with the workspace head, REST
    fallback triggered by the denial text only (both markers).
  - 2026-12-25 [python-coder/DK-900b-1]: The remote branch is compared with the --expect-head commit when one is named.
"""

from __future__ import annotations

import json
import re

from open_pr_config import StepError
from open_pr_session import Session, detail, fail

_PR_URL = re.compile(r"/pull/(\d+)")
_PR_FIELDS = "number,url,headRefName,baseRefName,state,isCrossRepository"
_FIELD_TYPES = {"number": int, "url": str, "headRefName": str, "baseRefName": str, "state": str}
_CREATE_FAILURES = ("step_create_failed", "step_rest_fallback_failed")


def _well_formed(item: object) -> bool:
    """True when *item* is a review object carrying every field the step reads, each of its type."""
    return isinstance(item, dict) and all(
        isinstance(item.get(key), kind) and not isinstance(item.get(key), bool)
        for key, kind in _FIELD_TYPES.items())


def open_reviews(session: Session) -> list[dict]:
    """Open reviews of this repository whose head is the branch; a look-up that cannot be read is failed."""
    args = ["pr", "list", "--repo", f"{session.host}/{session.slug}", "--head", session.head,
            "--state", "open", "--json", _PR_FIELDS, "--limit", "100"]
    proc = session.gh(args)
    if proc.returncode != 0:
        raise fail("step_probe_failed", "cannot look up the existing review", "gh", args, proc)
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        data = None
    if not isinstance(data, list) or not all(_well_formed(item) for item in data):
        raise fail("step_probe_failed", "the look-up did not print the list of reviews it asked for",
                   "gh", args, proc)
    return [pr for pr in data if pr["headRefName"] == session.head and pr["state"].upper() == "OPEN"
            and pr.get("isCrossRepository") is not True]


def choose(session: Session, reviews: list[dict]) -> dict | None:
    """The review that belongs to this delivery: the only one, else the one on the step's base.

    Zero or two matches of the base among several reviews is failed + step_probe_ambiguous.
    """
    if len(reviews) <= 1:
        return reviews[0] if reviews else None
    matching = [pr for pr in reviews if pr["baseRefName"] == session.base]
    if len(matching) == 1:
        return matching[0]
    numbers = " and ".join(str(pr["number"]) for pr in reviews)
    raise StepError("failed", "step_probe_ambiguous",
                    f"open reviews {numbers} exist for {session.head}; {len(matching)} of them have base {session.base}")


def remote_at_head(session: Session) -> None:
    """The remote branch exists and is at the workspace's head commit; anything else is step_unconfirmed."""
    args = ["ls-remote", "--heads", "origin", session.head]
    proc = session.run("git", args)
    local = session.expect_head or session.run("git", ["rev-parse", "HEAD"]).stdout.strip()
    refs: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        sha, _, ref = line.partition("\t")
        if ref:
            refs[ref] = sha
    if proc.returncode != 0 or not local or refs.get(f"refs/heads/{session.head}") != local:
        raise fail("step_unconfirmed", f"{session.head} is not on the remote at the workspace's head commit",
                   "git", args, proc)


def _visible(session: Session, number: int | None, reuse: bool) -> dict | None:
    """The review the look-up shows now: the reused one by number, a new one on the step's base."""
    reviews = open_reviews(session)
    if reuse:
        reviews = [pr for pr in reviews if pr["number"] == number]
    else:
        reviews = [pr for pr in reviews if pr["baseRefName"] == session.base]
    return choose(session, reviews)


def confirm(session: Session, number: int | None, *, reuse: bool) -> dict:
    """The remote branch at the workspace head and the review listed: only then is the review returned.

    The listing is the authority: its number and address are the ones reported, whatever the
    creation reply named. The look-up is repeated as the contract says, spaced as it says.
    """
    remote_at_head(session)
    interval = float(session.contract["confirmation_interval_seconds"])
    for attempt in range(int(session.contract["confirmation_attempts"])):
        if attempt:
            session.pause(interval)
        found = _visible(session, number, reuse)
        if found:
            return found
    named = f"review {number} cannot be seen" if number else "the creation reported no review number and none can be seen"
    raise StepError("failed", "step_unconfirmed", f"{named} after it was reported")


def _create_rest(session: Session, title: str, body_file: str, cli_detail: str) -> tuple[int, str]:
    """The REST fallback for the denial; the body still comes from the file."""
    args = ["api", "-X", "POST", f"repos/{session.slug}/pulls", "--hostname", session.host, "-f", f"title={title}",
            "-f", f"head={session.head}", "-f", f"base={session.base}", "-F", f"body=@{body_file}"]
    proc = session.gh(args)
    try:
        data = json.loads(proc.stdout) if proc.returncode == 0 else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict) or not isinstance(data.get("number"), int) or not data.get("html_url"):
        err = fail("step_rest_fallback_failed", "the REST fallback did not open the review", "gh", args, proc)
        err.detail = f"{cli_detail}\n{err.detail}"
        raise err
    return data["number"], data["html_url"]


def _is_denial(session: Session, output: str) -> bool:
    """True for the Enterprise Managed User denial of createPullRequest: both markers in the one output."""
    return session.contract["emu_denial_marker"] in output and session.contract["emu_block_marker"] in output


def create(session: Session, title: str, body_file: str) -> tuple[int | None, str, str]:
    """Create the review: command line first, REST only on the denial, never a third attempt."""
    args = ["pr", "create", "--repo", f"{session.host}/{session.slug}", "--head", session.head, "--base",
            session.base, "--title", title, "--body-file", body_file]
    proc = session.gh(args)
    if proc.returncode == 0:
        url = next((ln.strip() for ln in reversed(proc.stdout.splitlines()) if ln.strip()), "")
        match = _PR_URL.search(url)
        return (int(match.group(1)) if match else None), url, "cli"
    if not _is_denial(session, proc.stdout + proc.stderr):
        raise fail("step_create_failed", "gh pr create failed", "gh", args, proc)
    number, url = _create_rest(session, title, body_file, detail("gh", args, proc))
    return number, url, "rest"


def _look_again(session: Session, failure: StepError) -> dict:
    """After a failed creation: the review someone else opened meanwhile, else the creation's own failure."""
    try:
        found = choose(session, open_reviews(session))
    except StepError as err:
        raise failure from err
    if found is None:
        raise failure
    return found


def open_one(session: Session, title: str, body_file: str) -> dict:
    """Open the review (or reuse the one that won a race) and return the answer's fields."""
    try:
        number, url, path = create(session, title, body_file)
    except StepError as err:
        if err.code not in _CREATE_FAILURES:
            raise
        other = _look_again(session, err)
        seen = confirm(session, other["number"], reuse=True)
        return {"status": "reused", "pr_number": seen["number"], "pr_url": seen["url"]}
    seen = confirm(session, number, reuse=False)
    return {"status": "opened", "pr_number": seen["number"], "pr_url": seen["url"] or url, "path_used": path}
