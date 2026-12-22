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
    --title-file, --body-file, optional --base) whose answer and exit status (0 iff
    opened or reused) are the whole interface. The vocabulary (answer keys, reason-code
    families, cleared variables, limits) lives in config/open_pr_step.json and is read by
    open_pr_config.py, which also resolves the install configuration. A crash before an
    answer is composed leaves standard output empty.

DECISION HISTORY:
  - 2026-12-21 [python-coder/BO-4500c-1, BO-4500c-2, -2-i, -2-ii, -2-iii]: Created with the
    one-answer contract and the account settling (switch then verify per host, tokens
    cleared per child, install configuration found in every layout). Push, find-or-open
    and REST fallback are the minimum the contract needs to answer opened/reused.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from open_pr_config import StepError, bootstrap_answer, compose, load_contract, read_delivery

logger = logging.getLogger("open_pr")
_REMOTE = re.compile(r"^(?:(?P<scheme>[a-z][a-z0-9+.-]*)://)?(?:[^@/]+@)?(?P<host>[^/:]+)(?::\d*)?[:/](?P<path>.+?)(?:\.git)?/?$", re.I)
_LOGGED_IN = re.compile(r"Logged in to (\S+) (?:account|as) (\S+)")
_ACTIVE = re.compile(r"Active account:\s*true", re.I)
_SYMREF = re.compile(r"^ref:\s*refs/heads/(\S+)\s+HEAD\s*$", re.M)
_REJECTED = re.compile(r"!\s*\[rejected\]")
_PR_URL = re.compile(r"/pull/(\d+)")
_PR_FIELDS = "number,url,headRefName,baseRefName,state"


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
    parser.add_argument("--base")
    return parser.parse_args(argv)


class Session:
    """One call's state: contract, per-child environment, deadline and what is known so far."""

    def __init__(self, contract: dict, environ: dict[str, str]) -> None:
        self.contract = contract
        cleared = set(contract["cleared_environment_variables"])
        self.env = {k: v for k, v in environ.items() if k not in cleared}
        self.env["GIT_TERMINAL_PROMPT"] = "0"
        self.deadline = time.monotonic() + float(contract["step_time_limit_seconds"])
        self.workspace = Path.cwd()
        self.head = self.base = self.account = None
        self.host = self.slug = None

    def run(self, tool: str, args: list[str]) -> subprocess.CompletedProcess:
        """Run one child in the workspace under the cleaned environment; never raises on exit status."""
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise StepError("failed", "step_timed_out", "the step's time limit was reached")
        try:
            return subprocess.run([tool, *args], cwd=self.workspace, env=self.env, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                                  timeout=remaining, check=False)
        except subprocess.TimeoutExpired as exc:
            logger.warning("%s timed out: %s", tool, exc)
            raise StepError("failed", "step_timed_out", f"{tool} did not finish within the time limit") from exc
        except OSError as exc:
            logger.warning("cannot run %s: %s", tool, exc)
            code = "step_gh_unavailable" if tool == "gh" else "step_git_unavailable"
            raise StepError("failed", code, f"cannot run {tool}: {exc}") from exc

    def gh(self, args: list[str]) -> subprocess.CompletedProcess:
        """Run gh."""
        return self.run("gh", args)


def _detail(tool: str, args: list[str], proc: subprocess.CompletedProcess) -> str:
    """The failing call introduced by its command, its error output verbatim."""
    output = proc.stderr if proc.stderr.strip() else proc.stdout
    return f"$ {tool} {' '.join(args)}\n{output}"


def _fail(session: Session, code: str, reason: str, tool: str, args: list[str], proc) -> StepError:
    """A failed answer's error carrying the call's verbatim output."""
    logger.warning("%s: %s", code, reason)
    return StepError("failed", code, reason, _detail(tool, args, proc))


def _read_text(path_text: str | None, missing: tuple[str, str]) -> str:
    """Contents of a caller-written file; missing/not-found/empty are policy refusals."""
    if not path_text:
        raise StepError("refused", missing[0], missing[1])
    path = Path(path_text)
    if not path.is_file():
        raise StepError("refused", missing[0].replace("missing", "not_found"), f"file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning("cannot read %s: %s", path, exc)
        raise StepError("refused", missing[0].replace("missing", "unreadable"), f"cannot read {path}: {exc}") from exc
    if not text.strip():
        raise StepError("refused", missing[0].replace("missing", "empty"), f"file is empty: {path}")
    return text


def _title(args: argparse.Namespace) -> str:
    """The review title from exactly one of --title / --title-file."""
    if bool(args.title) == bool(args.title_file):
        raise StepError("refused", "policy_title_missing", "give exactly one of --title or --title-file")
    if args.title:
        return args.title
    return _read_text(args.title_file, ("policy_title_missing", "no title")).strip()


def _ssh_host(session: Session, alias: str) -> str:
    """The host an ssh alias stands for (ssh -G), never compared literally."""
    proc = session.run("ssh", ["-G", alias])
    for line in proc.stdout.splitlines():
        if line.lower().startswith("hostname "):
            return line.split(None, 1)[1].strip()
    raise _fail(session, "step_auth_status_unreadable", f"cannot determine the GitHub host behind {alias!r}",
                "ssh", ["-G", alias], proc)


def _locate(session: Session, configured: str | None) -> None:
    """Fill session.host and session.slug from the configured repository, else origin's URL."""
    proc = session.run("git", ["config", "--get", "remote.origin.url"])
    url = proc.stdout.strip()
    if proc.returncode != 0 or not url:
        raise StepError("refused", "policy_no_remote", "the workspace has no remote named origin")
    match = _REMOTE.match(url)
    if not match or len(match["path"].split("/")) != 2:
        raise StepError("failed", "step_repo_unresolved", f"cannot read owner/name from origin {url!r}")
    host = match["host"] if match["scheme"] in ("http", "https") else _ssh_host(session, match["host"])
    slug = match["path"]
    if configured:
        parts = configured.strip("/").split("/")
        host, slug = (parts[0], "/".join(parts[1:])) if len(parts) == 3 else (host, configured)
    session.host, session.slug = host, slug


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
                            f"(gh auth login --hostname {session.host})", _detail("gh", args, proc))
    args = ["auth", "status", "--hostname", session.host]
    proc = session.gh(args)
    active = _active_accounts(proc.stdout + proc.stderr).get(session.host.lower())
    if proc.returncode != 0 or not active:
        raise _fail(session, "step_auth_status_unreadable",
                    f"cannot read the active gh account for {session.host}", "gh", args, proc)
    session.account = active
    if named and active != named:
        raise StepError("refused", "policy_account_mismatch",
                        f"gh's active account for {session.host} is {active}, not the configured {named}")


def _json_out(session: Session, args: list[str], code: str, reason: str) -> object:
    """Run gh and parse its stdout as JSON; a non-zero exit or unparsable output is failed."""
    proc = session.gh(args)
    if proc.returncode != 0:
        raise _fail(session, code, reason, "gh", args, proc)
    try:
        return json.loads(proc.stdout)
    except ValueError as exc:
        raise _fail(session, "step_gh_output_unreadable", f"gh printed unreadable output: {exc}",
                    "gh", args, proc) from exc


def _default_branch(session: Session) -> str:
    """The default branch the remote reports now (its symbolic HEAD), never a local record or an assumed main."""
    args = ["ls-remote", "--symref", "origin", "HEAD"]
    proc = session.run("git", args)
    if proc.returncode != 0:
        raise _fail(session, "step_default_branch_unreadable", "cannot ask the remote for its default branch",
                    "git", args, proc)
    match = _SYMREF.search(proc.stdout)
    if not match:
        raise _fail(session, "step_default_branch_unreadable", "the remote named no default branch",
                    "git", args, proc)
    return match.group(1)


def _hosting_default_branch(session: Session) -> str:
    """The default branch the hosting service reports; only widens the protected set, never picks the base."""
    data = _json_out(session, ["repo", "view", f"{session.host}/{session.slug}", "--json", "defaultBranchRef"],
                     "step_default_branch_unreadable", "cannot read the repository's default branch")
    name = (data.get("defaultBranchRef") or {}).get("name") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name:
        raise StepError("failed", "step_default_branch_unreadable", "gh named no default branch")
    return name


def _has_nothing_to_deliver(session: Session) -> bool:
    """True when the branch holds no commit the base lacks, judged against the base as the remote holds it."""
    args = ["fetch", "--quiet", "origin", f"refs/heads/{session.base}"]
    proc = session.run("git", args)
    if proc.returncode != 0:
        raise _fail(session, "step_probe_failed", f"cannot read base {session.base} from the remote",
                    "git", args, proc)
    args = ["rev-list", "--count", "FETCH_HEAD..HEAD"]
    proc = session.run("git", args)
    if proc.returncode != 0 or not proc.stdout.strip().isdigit():
        raise _fail(session, "step_probe_failed", "cannot compare the branch with its base", "git", args, proc)
    return int(proc.stdout.strip()) == 0


def _push(session: Session) -> None:
    """Send the branch to origin and confirm it is there."""
    args = ["push", "--set-upstream", "origin", session.head]
    proc = session.run("git", args)
    if proc.returncode != 0:
        code = "step_push_rejected" if _REJECTED.search(proc.stderr) else "step_push_failed"
        raise _fail(session, code, f"git push of {session.head} failed", "git", args, proc)
    args = ["ls-remote", "--heads", "origin", session.head]
    proc = session.run("git", args)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise _fail(session, "step_unconfirmed", f"{session.head} is not on the remote after the push",
                    "git", args, proc)


def _open_reviews(session: Session) -> list[dict]:
    """Open reviews whose head is the branch; an unreadable look-up is never read as none."""
    data = _json_out(session, ["pr", "list", "--repo", f"{session.host}/{session.slug}", "--head", session.head,
                               "--state", "open", "--json", _PR_FIELDS, "--limit", "100"],
                     "step_probe_failed", "cannot look up the existing review")
    if not isinstance(data, list):
        raise StepError("failed", "step_gh_output_unreadable", "gh pr list did not print a list")
    return [pr for pr in data if isinstance(pr, dict) and pr.get("headRefName") == session.head
            and str(pr.get("state", "OPEN")).upper() == "OPEN" and isinstance(pr.get("number"), int)]


def _create_cli(session: Session, title: str, body_file: str) -> tuple[int | None, str | None, str]:
    """gh pr create; returns (number, url, "") on success or (None, None, error output)."""
    args = ["pr", "create", "--repo", f"{session.host}/{session.slug}", "--head", session.head, "--base",
            session.base, "--title", title, "--body-file", body_file]
    proc = session.gh(args)
    if proc.returncode == 0:
        url = next((ln.strip() for ln in reversed(proc.stdout.splitlines()) if ln.strip()), "")
        match = _PR_URL.search(url)
        if not match:
            raise _fail(session, "step_gh_output_unreadable", "gh pr create printed no review URL", "gh", args, proc)
        return int(match.group(1)), url, ""
    return None, None, _detail("gh", args, proc)


def _create_rest(session: Session, title: str, body_file: str, cli_detail: str) -> tuple[int, str]:
    """The REST fallback for the createPullRequest block; the body still comes from the file."""
    args = ["api", "-X", "POST", f"repos/{session.slug}/pulls", "--hostname", session.host, "-f", f"title={title}",
            "-f", f"head={session.head}", "-f", f"base={session.base}", "-F", f"body=@{body_file}"]
    proc = session.gh(args)
    try:
        data = json.loads(proc.stdout) if proc.returncode == 0 else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict) or not isinstance(data.get("number"), int) or not data.get("html_url"):
        err = _fail(session, "step_rest_fallback_failed", "the REST fallback did not open the review", "gh", args, proc)
        err.detail = f"{cli_detail}\n{err.detail}"
        raise err
    return data["number"], data["html_url"]


def _create(session: Session, title: str, body_file: str) -> tuple[int, str, str]:
    """Open the review: CLI first, REST only on the EMU createPullRequest block."""
    number, url, error = _create_cli(session, title, body_file)
    if number is not None:
        return number, url, "cli"
    if session.contract["emu_block_marker"] not in error:
        raise StepError("failed", "step_create_failed", "gh pr create failed", error)
    number, url = _create_rest(session, title, body_file, error)
    return number, url, "rest"


def _confirm(session: Session, number: int) -> dict:
    """Read the review back by head branch; opened/reused only once it can be seen.

    The listing is the authority: when the creation reply named another number than the one the
    look-up shows for the branch, the listed review is the one reported.
    """
    for _ in range(int(session.contract["confirmation_attempts"])):
        seen = _open_reviews(session)
        if len(seen) == 1:
            return seen[0]
        if len(seen) > 1:
            raise StepError("failed", "step_probe_ambiguous", f"{len(seen)} open reviews exist for {session.head}")
    raise StepError("failed", "step_unconfirmed", f"review {number} cannot be seen after it was reported")


def _deliver(session: Session, args: argparse.Namespace) -> dict:
    """Everything between the parsed request and the answer's fields."""
    if not args.workspace or not Path(args.workspace).is_dir():
        raise StepError("refused", "policy_workspace_invalid", f"--workspace is not a directory: {args.workspace}")
    session.workspace = Path(args.workspace).resolve()
    title = _title(args)
    body_file = str(Path(args.body_file).resolve()) if args.body_file else None
    _read_text(args.body_file, ("policy_body_file_missing", "--body-file is required"))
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
    if session.head in ("main", "master", default, _hosting_default_branch(session)):
        raise StepError("refused", "policy_protected_branch", f"{session.head} is a protected branch")
    if session.head == session.base:
        raise StepError("refused", "policy_base_is_head", "the review's base is the branch itself")
    _push(session)
    reviews = _open_reviews(session)
    if len(reviews) > 1:
        raise StepError("failed", "step_probe_ambiguous", f"{len(reviews)} open reviews exist for {session.head}")
    if reviews:
        found = _confirm(session, reviews[0]["number"])
        session.base = found.get("baseRefName") or session.base
        return {"status": "reused", "pr_number": found["number"], "pr_url": found.get("url")}
    if _has_nothing_to_deliver(session):
        raise StepError("refused", "policy_nothing_to_deliver",
                        f"{session.head} holds nothing that {session.base} lacks")
    number, url, path = _create(session, title, body_file)
    seen = _confirm(session, number)
    return {"status": "opened", "pr_number": seen["number"], "pr_url": seen.get("url") or url, "path_used": path}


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
