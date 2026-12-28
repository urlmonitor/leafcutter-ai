#!/usr/bin/env python3
"""
MODULE: merge_pr
GOAL: The one shared step that merges a reviewed pull request: settle the account the project
    names, look at the pull request, merge exactly the named commit and say in ONE JSON answer
    on standard output whether GitHub confirms it (status merged | refused | failed).
BUSINESS CONTEXT: BO-4600i-1-vii. A merge cannot be undone. A pull request found merged counts
    as merged and is never merged again, so the step is safe to repeat; an exit status of gh is
    never read as "merged". Only the approved commit goes into the approved target branch, and
    nothing is put into a merge queue or left to merge later.
ARCHITECTURE: Stdlib only. `merge_pr.py --project DIR --pr-url URL --head SHA --base BRANCH`;
    exit 0 iff merged. `merge_called` in the answer says whether `gh pr merge` was run: from then
    on an answer other than "merged" means unknown, not "not merged". With a merge queue on the
    target branch `gh pr merge` would queue or switch on auto-merge, so the queue is read first
    (GraphQL, the field gh itself decides on) and the call is not made. It does not judge the
    checks: the caller does. The merge method and the answer's
    vocabulary are config/merge_pr_step.json; account, child runner and cleared token variables
    are those of the shared review step (open_pr*.py). gh's output is quoted only as its first
    line with tokens removed.

DECISION HISTORY:
  - 2026-12-28 [python-coder/BO-4600i-1-vii]: Created.
  - 2026-12-28 [python-coder/BO-4600i-1-vii]: A changed target branch was merged into, a merge
    queue made the call merge later, and an unconfirmed call looked like no call.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import NoReturn
from urllib.parse import urlsplit

from open_pr_config import StepError, bootstrap_answer, compose, load_contract, read_delivery
from open_pr_session import Session, settle_account

logger = logging.getLogger("merge_pr")

CONTRACT_NAME = "merge_pr_step.json"
METHODS = ("merge", "squash", "rebase")
_SHA = re.compile(r"^[0-9a-f]{40,64}$")
_PR_URL = re.compile(r"^https://[^/\s@]+/[^/\s]+/[^/\s]+/pull/\d+$")
_TOKEN_SHAPE = re.compile(r"\b(gh[pousr]_|github_pat_)[A-Za-z0-9_]+")
_SECRET_VARIABLES = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN")
_REASON_CHARS = 300
_QUEUE_QUERY = ("query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)"
                "{pullRequest(number:$number){isMergeQueueEnabled isInMergeQueue}}}")


class _Parser(argparse.ArgumentParser):
    """Argument parser that answers an unknown or malformed option instead of exiting."""

    def error(self, message: str) -> NoReturn:
        raise StepError("refused", "policy_unknown_option", f"unknown or malformed option: {message}")


def _parse(argv: list[str]) -> argparse.Namespace:
    parser = _Parser(add_help=False, allow_abbrev=False)
    parser.add_argument("--project")
    parser.add_argument("--pr-url")
    parser.add_argument("--head")
    parser.add_argument("--base")
    args = parser.parse_args(argv)
    if not args.project or not Path(args.project).is_dir():
        raise StepError("refused", "policy_project_invalid", f"--project is not a directory: {args.project}")
    if not _PR_URL.match(args.pr_url or ""):
        raise StepError("refused", "policy_request_invalid", "--pr-url is no pull request address")
    if not _SHA.match(args.head or ""):
        raise StepError("refused", "policy_request_invalid", "--head is no full commit id")
    if not args.base:
        raise StepError("refused", "policy_request_invalid", "--base names no target branch")
    return args


def _own_contract() -> dict:
    """This step's contract, beside the install or in the source tree."""
    here = Path(__file__).resolve().parent
    places = [here.parent / "config" / CONTRACT_NAME, here.parent.parent / "config" / CONTRACT_NAME]
    found = next((place for place in places if place.is_file()), places[0])
    try:
        data = json.loads(found.read_text(encoding="utf-8"))
        lacking = {"answer_version", "answer_keys", "statuses", "status_families", "reason_codes",
                   "merge_method", "confirmation_attempts", "confirmation_interval_seconds"} - set(data)
    except (OSError, ValueError, TypeError) as exc:
        logger.warning("cannot use %s: %s", found, exc)
        raise StepError("failed", "step_config_unreadable", f"cannot use {found}: {exc}") from exc
    if lacking:
        raise StepError("failed", "step_config_unreadable", f"{found} lacks {', '.join(sorted(lacking))}")
    return data


def _clean(text: str) -> str:
    """The first line of *text* without any token."""
    for name in _SECRET_VARIABLES:
        if os.environ.get(name):
            text = text.replace(os.environ[name], "***")
    lines = _TOKEN_SHAPE.sub("***", text).strip().splitlines()
    return lines[0][:_REASON_CHARS] if lines else "no output"


def _view(session: Session, url: str) -> tuple[str, str, str]:
    """(state, newest commit, target branch) now; an unclear answer is step_state_unreadable."""
    proc = session.gh(["pr", "view", url, "--json", "state,headRefOid,baseRefName"])
    try:
        data = json.loads(proc.stdout) if proc.returncode == 0 else {}
        state, head, base = data.get("state"), data.get("headRefOid"), data.get("baseRefName")
    except (ValueError, AttributeError) as exc:
        logger.warning("gh pr view printed no usable answer: %s", exc)
        state = head = base = None
    if state not in ("OPEN", "MERGED", "CLOSED") or not isinstance(head, str) \
            or not (isinstance(base, str) and base):
        raise StepError("failed", "step_state_unreadable",
                        f"the pull request cannot be read: {_clean(proc.stderr or proc.stdout)}")
    return state, head, base


def _require_no_queue(session: Session, url: str, base: str) -> None:
    """Refuse unless GitHub says clearly that the target branch uses no merge queue."""
    owner, name, _, number = urlsplit(url).path.strip("/").split("/")
    proc = session.gh(["api", "--hostname", str(session.host), "graphql", "-f", f"query={_QUEUE_QUERY}",
                       "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={number}"])
    try:
        data = json.loads(proc.stdout) if proc.returncode == 0 else {}
        found = data["data"]["repository"]["pullRequest"]
        flags = (found["isMergeQueueEnabled"], found["isInMergeQueue"])
    except (ValueError, KeyError, TypeError) as exc:
        logger.warning("whether %s uses a merge queue cannot be read: %r", base, exc)
        flags = (None, None)
    if not all(isinstance(flag, bool) for flag in flags):
        raise StepError("failed", "step_merge_queue_unreadable",
                        f"whether {base} uses a merge queue cannot be read: "
                        f"{_clean(proc.stderr or proc.stdout)}")
    if any(flags):
        raise StepError("refused", "policy_merge_queue",
                        f"the target branch {base} uses a merge queue, so this run does not merge; "
                        "the pull request has to be merged on GitHub")


def _confirmed(session: Session, contract: dict, url: str) -> bool:
    """Whether GitHub says, within the contract's attempts, that the pull request is merged."""
    for attempt in range(contract["confirmation_attempts"]):
        if attempt:
            session.pause(contract["confirmation_interval_seconds"])
        try:
            if _view(session, url)[0] == "MERGED":
                return True
        except StepError as err:
            logger.warning("the merge cannot be confirmed yet: %s", err.reason)
    return False


def _require_approved(head: str, base: str, args: argparse.Namespace) -> None:
    """Refuse a commit or a target branch other than the approved ones."""
    if head != args.head:
        raise StepError("refused", "policy_head_moved",
                        f"the newest commit is {head[:12]}, not the expected {args.head[:12]}")
    if base != args.base:
        raise StepError("refused", "policy_base_changed",
                        f"the target branch is {base}, not the approved {args.base}")


def _merge(session: Session, contract: dict, args: argparse.Namespace, fields: dict) -> dict:
    """Merge the approved commit of an open pull request and confirm it."""
    method = contract["merge_method"]
    if method not in METHODS:
        raise StepError("refused", "policy_merge_method_invalid",
                        f"merge_method is {method!r}, expected one of {', '.join(METHODS)}")
    session.workspace = Path(args.project).resolve()
    session.host = urlsplit(args.pr_url).hostname
    # Switch to the named account, or read gh's own; a mismatch ends the call before any merge.
    settle_account(session, read_delivery(session.workspace, session.contract)["account"])
    state, head, base = _view(session, args.pr_url)
    if state == "MERGED":
        return {"performed": False}
    if state == "CLOSED":
        raise StepError("refused", "policy_pull_request_closed", "the pull request is closed")
    _require_approved(head, base, args)
    _require_no_queue(session, args.pr_url, base)
    # Told before the call: whatever happens from here on, the outcome may be a merge.
    fields["merge_called"] = True
    proc = session.gh(["pr", "merge", args.pr_url, f"--{method}", "--match-head-commit", args.head])
    if _confirmed(session, contract, args.pr_url):
        return {"performed": True}
    if proc.returncode != 0:
        raise StepError("failed", "step_merge_failed", f"gh did not merge: {_clean(proc.stderr or proc.stdout)}")
    raise StepError("failed", "step_unconfirmed", "gh reported success, but GitHub does not say merged")


def _answer(session: Session, contract: dict, argv: list[str]) -> dict:
    """The one answer of this call; every StepError becomes its answer."""
    fields: dict = {"merge_called": False}
    try:
        args = _parse(argv)
        fields = {"pr_number": int(args.pr_url.rsplit("/", 1)[1]), "pr_url": args.pr_url,
                  "head": args.head, "merge_method": contract["merge_method"],
                  "merge_called": False}
        result = _merge(session, contract, args, fields)
        return compose(contract, "merged", {**fields, **result, "account": session.account})
    except StepError as err:
        status, code, reason = err.status, err.code, _clean(err.reason)
    except Exception as exc:  # noqa: BLE001 - boundary: answered as step_internal_error
        logger.error("internal error: %s", type(exc).__name__)
        status, code, reason = "failed", "step_internal_error", f"internal error: {type(exc).__name__}"
    return compose(contract, status,
                   {**fields, "account": session.account, "reason_code": code, "reason": reason})


def main(argv: list[str] | None = None) -> int:
    """Run the step; print exactly one JSON answer. Exit 0 iff merged."""
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="[merge_pr] %(message)s")
    try:
        contract = _own_contract()
        session = Session(load_contract(), dict(os.environ))
    except StepError as err:
        sys.stdout.write(json.dumps({**bootstrap_answer(err), "merge_called": False}) + "\n")
        return 1
    answer = _answer(session, contract, sys.argv[1:] if argv is None else list(argv))
    sys.stdout.write(json.dumps(answer) + "\n")
    sys.stdout.flush()
    return 0 if answer["status"] == "merged" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, TypeError, OSError) as exc:
        print(f"[merge_pr] no answer could be composed: {type(exc).__name__}", file=sys.stderr)
        sys.exit(1)
