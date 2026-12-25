#!/usr/bin/env python3
"""
MODULE: open_pr
GOAL: The one shared step that sends finished work for review: settle the GitHub account
    the project names, push the branch, find or open the review and say so in ONE JSON
    answer on standard output (status opened | reused | refused | failed).
BUSINESS CONTEXT: BO-4500c. Six copies of this recipe hard-coded a personal account,
    ignored GH_TOKEN and counted a reply that did nothing as done. This step reads the
    account from the install configuration only, proves a switch took by reading gh's
    own report for the repository's host, clears token variables from every child it
    starts and asserts "opened"/"reused" against observable state.
ARCHITECTURE: Stdlib only, framework neutral: a plain command (--workspace, --title or
    --title-file, --body-file, optional --base and --expect-head) whose answer and exit status (0 iff
    opened or reused) are the whole interface. The vocabulary (answer keys, reason-code
    families, cleared variables, limits) lives in config/open_pr_step.json and is read by
    open_pr_config.py, which also resolves the install configuration. The per-call state
    and child runner are in open_pr_session.py, the review look-up / creation / confirmation
    in open_pr_review.py. A crash before an answer is composed leaves standard output empty.

DECISION HISTORY:
  - 2026-12-21 [python-coder/BO-4500c-1, BO-4500c-2, -2-i, -2-ii, -2-iii]: Created with the
    one-answer contract and the account settling (switch then verify per host, tokens
    cleared per child, install configuration found in every layout). Push, find-or-open
    and REST fallback are the minimum the contract needs to answer opened/reused.
  - 2026-12-22 [python-coder/BO-4500c-4]: Review look-up, creation and confirmation moved to
    open_pr_review.py, Session to open_pr_session.py. A blank --title and a title file that
    cannot be read are policy_title_missing (no code outside the contract is invented); a
    body file is judged by its bytes; the repository named by the install configuration is
    the REST target. An origin on a drive path (C:/...) is a local path, step_repo_unresolved,
    not an ssh host named "C".
  - 2026-12-25 [python-coder/DK-900b-1]: --expect-head, so a commit somebody else makes
    before the push is not sent with the caller's work.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from pathlib import Path

from open_pr_config import StepError, bootstrap_answer, compose, load_contract, read_delivery
from open_pr_review import choose, confirm, open_one, open_reviews, remote_at_head
from open_pr_session import Session, fail, detail, json_out

logger = logging.getLogger("open_pr")
_REMOTE = re.compile(r"^(?:(?P<scheme>[a-z][a-z0-9+.-]*)://)?(?:[^@/]+@)?(?P<host>[^/:]+)(?::\d*)?[:/](?P<path>.+?)(?:\.git)?/?$", re.I)
_DRIVE_PATH = re.compile(r"^[A-Za-z]:[\\/]")  # C:/repos/x.git is a local path, not host "C"
_LOGGED_IN = re.compile(r"Logged in to (\S+) (?:account|as) (\S+)")
_ACTIVE = re.compile(r"Active account:\s*true", re.I)
_SYMREF = re.compile(r"^ref:\s*refs/heads/(\S+)\s+HEAD\s*$", re.M)
_REJECTED = re.compile(r"!\s*\[rejected\]")
_ONE_TRAILING_NEWLINE = re.compile(r"\r?\n\Z")


class _Parser(argparse.ArgumentParser):
    """Argument parser that answers an unknown or malformed option instead of exiting."""

    def error(self, message: str) -> None:
        """Refuse with policy_unknown_option (never argparse's usage text or a bare exit 2)."""
        raise StepError("refused", "policy_unknown_option", f"unknown or malformed option: {message}")


def _parse(argv: list[str]) -> argparse.Namespace:
    """Parse the step's only inputs."""
    parser = _Parser(add_help=False, allow_abbrev=False)
    parser.add_argument("--workspace")
    parser.add_argument("--title")
    parser.add_argument("--title-file")
    parser.add_argument("--body-file")
    parser.add_argument("--expect-head")
    parser.add_argument("--base")
    return parser.parse_args(argv)


def _body_file(path_text: str | None) -> str:
    """The caller's body file as an absolute path, after checking it by its bytes (never rewritten)."""
    if not path_text:
        raise StepError("refused", "policy_body_file_missing", "--body-file is required")
    path = Path(path_text)
    if not path.is_file():
        raise StepError("refused", "policy_body_file_not_found", f"body file not found: {path}")
    try:
        size = len(path.read_bytes())
    except OSError as exc:
        logger.warning("cannot read %s: %s", path, exc)
        raise StepError("refused", "policy_body_file_unreadable", f"cannot read {path}: {exc}") from exc
    if size == 0:
        raise StepError("refused", "policy_body_file_empty", f"body file is empty: {path}")
    return str(path.resolve())


def _title_file_text(path_text: str) -> str:
    """A title file's text without its one trailing newline; one that cannot be read gives no title."""
    try:
        text = Path(path_text).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning("cannot read %s: %s", path_text, exc)
        raise StepError("refused", "policy_title_missing", f"--title-file {path_text} cannot be read: {exc}") from exc
    return _ONE_TRAILING_NEWLINE.sub("", text, count=1)


def _title(args: argparse.Namespace) -> str:
    """The review title from exactly one of --title / --title-file, as given (blank is no title)."""
    given = [(name, value) for name, value in (("--title", args.title), ("--title-file", args.title_file))
             if value is not None]
    if len(given) != 1:
        raise StepError("refused", "policy_title_missing", "give exactly one of --title or --title-file")
    name, value = given[0]
    text = value if name == "--title" else _title_file_text(value)
    if not text.strip():
        raise StepError("refused", "policy_title_missing", f"{name} holds no title")
    return text


def _ssh_host(session: Session, alias: str) -> str:
    """The host an ssh alias stands for (ssh -G), never compared literally."""
    proc = session.run("ssh", ["-G", alias])
    for line in proc.stdout.splitlines():
        if line.lower().startswith("hostname "):
            return line.split(None, 1)[1].strip()
    raise fail("step_auth_status_unreadable", f"cannot determine the GitHub host behind {alias!r}",
               "ssh", ["-G", alias], proc)


def _locate(session: Session, configured: str | None) -> None:
    """Fill session.host from origin's address and session.slug from the configured repository, else origin."""
    proc = session.run("git", ["config", "--get", "remote.origin.url"])
    url = proc.stdout.strip()
    if proc.returncode != 0 or not url:
        raise StepError("refused", "policy_no_remote", "the workspace has no remote named origin")
    match = _REMOTE.match(url)
    if not match or len(match["path"].split("/")) != 2 or _DRIVE_PATH.match(url):
        raise StepError("failed", "step_repo_unresolved", f"cannot read owner/name from origin {url!r}")
    session.host = match["host"] if match["scheme"] in ("http", "https") else _ssh_host(session, match["host"])
    session.slug = configured or match["path"]


def _active_accounts(output: str) -> dict[str, str]:
    """Active account per host from gh's report (one block per host; never first-marker-wins)."""
    active: dict[str, str] = {}
    host = account = None
    for line in output.splitlines():
        logged = _LOGGED_IN.search(line)
        if logged:
            host, account = logged.group(1).lower(), logged.group(2)
        elif _ACTIVE.search(line) and host:
            active[host] = account
    return active


def _settle_account(session: Session, named: str | None) -> None:
    """Switch to the named account (if any), then read the active one for the repository host."""
    if named:
        args = ["auth", "switch", "--hostname", session.host, "--user", named]
        proc = session.gh(args)
        if proc.returncode != 0:
            raise StepError("refused", "policy_account_not_logged_in",
                            f"gh holds no login for {named}; a person must log that account in to gh "
                            f"(gh auth login --hostname {session.host})", detail("gh", args, proc))
    args = ["auth", "status", "--hostname", session.host]
    proc = session.gh(args)
    active = _active_accounts(proc.stdout + proc.stderr).get(session.host.lower())
    if proc.returncode != 0 or not active:
        raise fail("step_auth_status_unreadable",
                   f"cannot read the active gh account for {session.host}", "gh", args, proc)
    session.account = active
    if named and active != named:
        raise StepError("refused", "policy_account_mismatch",
                        f"gh's active account for {session.host} is {active}, not the configured {named}")


def _default_branch(session: Session) -> str:
    """The default branch the remote reports now (its symbolic HEAD), never a local record or an assumed main."""
    args = ["ls-remote", "--symref", "origin", "HEAD"]
    proc = session.run("git", args)
    if proc.returncode != 0:
        raise fail("step_default_branch_unreadable", "cannot ask the remote for its default branch",
                   "git", args, proc)
    match = _SYMREF.search(proc.stdout)
    if not match:
        raise fail("step_default_branch_unreadable", "the remote named no default branch", "git", args, proc)
    return match.group(1)


def _has_default_branch_name(data: object) -> bool:
    """True when *data* is {"defaultBranchRef": {"name": <non-empty text>}}, the one shape asked for."""
    ref = data.get("defaultBranchRef") if isinstance(data, dict) else None
    name = ref.get("name") if isinstance(ref, dict) else None
    return isinstance(name, str) and bool(name)


def _hosting_default_branch(session: Session) -> str:
    """The default branch the hosting service reports; only widens the protected set, never picks the base."""
    args = ["repo", "view", f"{session.host}/{session.slug}", "--json", "defaultBranchRef"]
    data = json_out(session, args, "step_default_branch_unreadable", "cannot read the repository's default branch",
                    shape=_has_default_branch_name)
    return data["defaultBranchRef"]["name"]


def _has_nothing_to_deliver(session: Session) -> bool:
    """True when the branch holds no commit the base lacks, judged against the base as the remote holds it."""
    args = ["fetch", "--quiet", "origin", f"refs/heads/{session.base}"]
    proc = session.run("git", args)
    if proc.returncode != 0:
        raise fail("step_probe_failed", f"cannot read base {session.base} from the remote", "git", args, proc)
    args = ["rev-list", "--count", "FETCH_HEAD..HEAD"]
    proc = session.run("git", args)
    if proc.returncode != 0 or not proc.stdout.strip().isdigit():
        raise fail("step_probe_failed", "cannot compare the branch with its base", "git", args, proc)
    return int(proc.stdout.strip()) == 0


def _push(session: Session) -> None:
    """Send the branch to origin and confirm it is there, at the workspace's head commit.

    With --expect-head only that commit is sent, and only while it is still the head.
    """
    what = session.head
    if session.expect_head:
        now = session.run("git", ["rev-parse", "HEAD"]).stdout.strip()
        if now != session.expect_head:
            raise StepError("refused", "policy_head_moved",
                            f"HEAD is {now or 'unreadable'}, not the expected {session.expect_head}")
        what = f"{session.expect_head}:refs/heads/{session.head}"
    args = ["push", "--set-upstream", "origin", what]
    proc = session.run("git", args)
    if proc.returncode != 0:
        code = "step_push_rejected" if _REJECTED.search(proc.stderr) else "step_push_failed"
        raise fail(code, f"git push of {session.head} failed", "git", args, proc)
    remote_at_head(session)


def _deliver(session: Session, args: argparse.Namespace) -> dict:
    """Everything between the parsed request and the answer's fields."""
    if not args.workspace or not Path(args.workspace).is_dir():
        raise StepError("refused", "policy_workspace_invalid", f"--workspace is not a directory: {args.workspace}")
    session.workspace = Path(args.workspace).resolve()
    session.expect_head = args.expect_head
    title = _title(args)
    body_file = _body_file(args.body_file)
    inside = session.run("git", ["rev-parse", "--is-inside-work-tree"])
    if inside.returncode != 0:
        raise StepError("refused", "policy_workspace_invalid", f"{session.workspace} is not a git work tree")
    delivery = read_delivery(session.workspace, session.contract)
    session.head = session.run("git", ["symbolic-ref", "-q", "--short", "HEAD"]).stdout.strip()
    if not session.head:
        raise StepError("refused", "policy_detached_head", "the workspace is on no branch")
    _locate(session, delivery["repository"])
    _settle_account(session, delivery["account"])
    default = _default_branch(session)
    session.base = args.base or default
    if session.head in (*session.contract["always_protected_branches"], default, _hosting_default_branch(session)):
        raise StepError("refused", "policy_protected_branch", f"{session.head} is a protected branch")
    if session.head == session.base:
        raise StepError("refused", "policy_base_is_head", "the review's base is the branch itself")
    _push(session)
    found = choose(session, open_reviews(session))
    if found:
        seen = confirm(session, found["number"], reuse=True)
        session.base = seen["baseRefName"]
        return {"status": "reused", "pr_number": seen["number"], "pr_url": seen["url"]}
    if _has_nothing_to_deliver(session):
        raise StepError("refused", "policy_nothing_to_deliver",
                        f"{session.head} holds nothing that {session.base} lacks")
    return open_one(session, title, body_file)


def _answer_fields(session: Session, args: list[str]) -> tuple[str, dict]:
    """Run the delivery; return (status, fields), every StepError becoming its answer."""
    try:
        fields = _deliver(session, _parse(args))
        return fields.pop("status"), fields
    except StepError as err:
        return err.status, {"reason_code": err.code, "reason": err.reason, "detail": err.detail}
    except Exception as exc:  # noqa: BLE001 - boundary: answered as step_internal_error, never a traceback
        logger.exception("internal error")
        return "failed", {"reason_code": "step_internal_error", "reason": f"internal error: {exc}"}


def main(argv: list[str] | None = None) -> int:
    """Run the step; print exactly one JSON answer. Exit 0 iff opened or reused."""
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="[open_pr] %(message)s")
    request = sys.argv[1:] if argv is None else list(argv)
    try:
        contract = load_contract()
    except StepError as err:
        text = json.dumps(bootstrap_answer(err))
        sys.stdout.write(text + "\n")
        return 1
    session = Session(contract, dict(os.environ))
    status, fields = _answer_fields(session, request)
    fields.setdefault("head", session.head)
    fields.setdefault("base", session.base)
    fields.setdefault("account", session.account)
    text = json.dumps(compose(contract, status, fields))
    sys.stdout.write(text + "\n")
    sys.stdout.flush()
    return 0 if status in ("opened", "reused") else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, TypeError, OSError) as exc:
        print(f"[open_pr] no answer could be composed: {exc}", file=sys.stderr)
        sys.exit(1)
