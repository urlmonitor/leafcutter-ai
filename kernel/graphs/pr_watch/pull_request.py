"""
MODULE: kernel.graphs.pr_watch.pull_request
GOAL: The one reading of a pull request on GitHub: its state, newest commit, the required
    checks of its target branch and what each of them has reported.
BUSINESS CONTEXT: DK-900b-1-i, DK-900e-1-iii, BO-4600i-1-vii. A run never takes a
    notification's word. A reading that fails or is unclear is PullRequestUnreadable: never
    "merged" and never "requires no checks".
ARCHITECTURE: Stands alone (no watcher, no graph). Only `gh api` GET calls, each with a time
    limit. Required names come from the rulesets (rules/branches) and from classic protection
    as the branch endpoint shows it, not from /protection (admin rights) and not from the checks
    that have reported. A named account is used by handing its token to the child process
    only; gh's active account is never switched, and no token reaches a message or a log.
    Of several reports of one name the worst wins; a newer run of the same app in the same
    check suite replaces the older one.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
import json
import logging
import os
import re
import subprocess
from typing import Any
from urllib.parse import quote, urlsplit

from kernel.graphs.pr_watch.gh_call import run_gh

logger = logging.getLogger(__name__)

CALL_TIMEOUT_SECONDS = 30.0
_PAGE = 100
_PAGES = 50
_REASON_CHARS = 300
#: Removed from every child, as the shared review step does; the enterprise ones stay.
_CLEARED_VARIABLES = ("GH_TOKEN", "GITHUB_TOKEN")
#: Their values never appear in a message.
_SECRET_VARIABLES = (*_CLEARED_VARIABLES, "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN")
#: GitHub's 403 upgrade answer, apart from every JSON value (null included).
_PLAN_LACKS = object()
_TOKEN_SHAPE = re.compile(r"\b(gh[pousr]_|github_pat_)[A-Za-z0-9_]+")
_PR_PATH = re.compile(r"^/([^/]+/[^/]+)/pull/([0-9]+)/?$")


class PullRequestUnreadable(Exception):
    """GitHub gave no readable answer; the message says why and holds no token."""


@dataclass(frozen=True)
class PullRequestRef:
    """Which pull request: host, owner/name and number."""

    host: str
    repository: str
    number: int


@dataclass(frozen=True)
class PullRequest:
    """What GitHub says about the pull request now."""

    number: int
    url: str
    #: "open", "merged" or "closed" (closed without a merge).
    state: str
    head_sha: str
    base_branch: str
    #: None while GitHub has not decided it.
    mergeable: bool | None


@dataclass(frozen=True)
class RequiredCheck:
    """One required check of a branch."""

    name: str
    #: The app that alone can satisfy it; None: any.
    app_id: int | None = None


@dataclass(frozen=True)
class Report:
    """One check run or commit status of a commit."""

    name: str
    #: None for a commit status, which does not say its app.
    app_id: int | None
    is_status: bool
    result: str | None
    #: The id of a check run; a later run has a higher one.
    number: int = 0
    queued: bool = False


def ref_of(url: object) -> PullRequestRef:
    """Return the pull request an address names.

    Raises:
        PullRequestUnreadable: If it is no pull request address.
    """
    parts = urlsplit(url if isinstance(url, str) else "")
    found = _PR_PATH.match(parts.path)
    if not parts.hostname or found is None:
        message = f"no pull request address: {url!r}"
        raise PullRequestUnreadable(message)
    return PullRequestRef(parts.hostname, found.group(1), int(found.group(2)))


def _is_upgrade_answer(done: subprocess.CompletedProcess[str]) -> bool:
    """GitHub's clear answer that the repository's plan has no such rules."""
    return ("HTTP 403" in done.stderr
            and "upgrade to github" in (done.stdout + done.stderr).lower())


class Reader:
    """Reads one host's pull requests with one account. Make a new one for each look."""

    def __init__(
        self, *, account: str | None = None, timeout_seconds: float = CALL_TIMEOUT_SECONDS,
    ) -> None:
        """Keep the account the project names (None: gh's own) and the limit per call."""
        self._account = account
        self._timeout = timeout_seconds
        self._token: str | None = None

    def _clean(self, text: str) -> str:
        """The first line of what a call said, without any token."""
        for secret in (self._token, *(os.environ.get(name) for name in _SECRET_VARIABLES)):
            if secret:
                text = text.replace(secret, "***")
        lines = _TOKEN_SHAPE.sub("***", text).strip().splitlines()
        return lines[0][:_REASON_CHARS] if lines else "no output"

    def _run(self, args: list[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
        """Run one gh call within the time limit."""
        try:
            return run_gh(args, env, self._timeout)
        except subprocess.TimeoutExpired as exc:
            logger.warning("gh did not answer within %s seconds", self._timeout)
            message = f"gh did not answer within {self._timeout:g} seconds"
            raise PullRequestUnreadable(message) from exc
        except OSError as exc:
            logger.warning("gh cannot be run: %s", exc)
            message = f"gh cannot be run: {exc}"
            raise PullRequestUnreadable(message) from exc

    def _environment(self, host: str) -> dict[str, str]:
        """The child's environment: no inherited token, the named account's own if any."""
        env = {key: value for key, value in os.environ.items() if key not in _CLEARED_VARIABLES}
        env["GH_PROMPT_DISABLED"] = "1"
        if self._account is None:
            return env
        if self._token is None:
            done = self._run(["auth", "token", "--hostname", host, "--user", self._account], env)
            if done.returncode != 0 or not done.stdout.strip():
                # Standard output is never quoted here: it is where the token would be.
                message = (f"the account {self._account} cannot be used on {host}: "
                           f"{self._clean(done.stderr)}")
                raise PullRequestUnreadable(message)
            self._token = done.stdout.strip()
        public = host == "github.com" or host.endswith(".ghe.com")
        env["GH_TOKEN" if public else "GH_ENTERPRISE_TOKEN"] = self._token
        return env

    def _get(self, ref: PullRequestRef, path: str, *, plan_may_lack: bool = False) -> Any:
        """GET one address of the repository as JSON.

        With plan_may_lack, GitHub's 403 upgrade answer returns _PLAN_LACKS; every other
        failure, a 404 included, is unreadable.
        """
        address = f"repos/{ref.repository}/{path}"
        done = self._run(["api", "--hostname", ref.host, address], self._environment(ref.host))
        if done.returncode != 0:
            if plan_may_lack and _is_upgrade_answer(done):
                logger.debug("%s: this repository's plan has no such rules", address)
                return _PLAN_LACKS
            message = f"{address}: {self._clean(done.stderr or done.stdout)}"
            raise PullRequestUnreadable(message)
        try:
            return json.loads(done.stdout)
        except ValueError as exc:
            logger.warning("%s gave unreadable JSON", address)
            message = f"{address}: unreadable answer: {exc}"
            raise PullRequestUnreadable(message) from exc

    def _pages(
        self, ref: PullRequestRef, path: str, pick: Callable[[Any], Any], *,
        plan_may_lack: bool = False,
    ) -> list[Any]:
        """Every item of a paged list; pick takes the list out of one page's answer."""
        items: list[Any] = []
        for page in range(1, _PAGES + 1):
            answer = self._get(ref, f"{path}?per_page={_PAGE}&page={page}",
                               plan_may_lack=plan_may_lack)
            if answer is _PLAN_LACKS:
                return items
            found = pick(answer)
            if not isinstance(found, list):
                message = f"{path}: the answer is not the list asked for"
                raise PullRequestUnreadable(message)
            items += found
            if len(found) < _PAGE:
                return items
        message = f"{path}: more than {_PAGES} pages"
        raise PullRequestUnreadable(message)

    def pull_request(self, ref: PullRequestRef) -> PullRequest:
        """Return the pull request's state, newest commit and target branch.

        Raises:
            PullRequestUnreadable: If GitHub does not say it clearly.
        """
        data = self._get(ref, f"pulls/{ref.number}")
        try:
            merged, state = data["merged"], data["state"]
            head, base = data["head"]["sha"], data["base"]["ref"]
            url, mergeable = data["html_url"], data.get("mergeable")
        except (KeyError, TypeError, AttributeError) as exc:
            logger.warning("pull request %s: unexpected answer: %r", ref.number, exc)
            message = f"pull request {ref.number}: the answer lacks {exc}"
            raise PullRequestUnreadable(message) from exc
        if not isinstance(merged, bool) or state not in ("open", "closed") \
                or not (isinstance(head, str) and head and isinstance(base, str) and base):
            message = f"pull request {ref.number}: the answer does not say how it stands"
            raise PullRequestUnreadable(message)
        return PullRequest(ref.number, str(url), "merged" if merged else state, head, base,
                           mergeable if isinstance(mergeable, bool) else None)

    def required_checks(self, ref: PullRequestRef, branch: str) -> tuple[RequiredCheck, ...]:
        """Return what the target branch requires, from rulesets and classic protection.

        Raises:
            PullRequestUnreadable: If either cannot be read or has not the expected shape;
                only the 403 upgrade answer counts as "none from here".
        """
        name = quote(branch, safe="")
        rules = self._pages(ref, f"rules/branches/{name}", lambda answer: answer,
                            plan_may_lack=True)
        info = self._get(ref, f"branches/{name}", plan_may_lack=True)
        try:
            found = _ruleset_checks(rules)
            if info is not _PLAN_LACKS:
                found += _protected_checks(info)
        except (KeyError, TypeError, AttributeError) as exc:
            logger.warning("rules of branch %s: unexpected answer: %r", branch, exc)
            message = f"the rules of branch {branch} cannot be read: {exc!r}"
            raise PullRequestUnreadable(message) from exc
        return tuple(dict.fromkeys(found))

    def reports(self, ref: PullRequestRef, sha: str) -> list[Report]:
        """Every check run (the newest of each) and commit status of one commit."""
        runs = self._pages(ref, f"commits/{sha}/check-runs",
                           lambda answer: _member(answer, "check_runs"))
        statuses = self._pages(ref, f"commits/{sha}/status",
                               lambda answer: _member(answer, "statuses"))
        try:
            found = _newest_runs(runs)
            found += [Report(_text(item["context"]), None, True,
                              None if item["state"] == "pending" else _text(item["state"]))
                      for item in statuses]
        except (KeyError, TypeError, AttributeError) as exc:
            logger.warning("checks of %s: unexpected answer: %r", sha, exc)
            message = f"the checks of commit {sha} cannot be read: {exc!r}"
            raise PullRequestUnreadable(message) from exc
        return found

    def required_results(
        self, ref: PullRequestRef, found: PullRequest,
    ) -> dict[str, str | None]:
        """Return every required check of the newest commit with its result.

        None means still running or not reported yet (by the app the rule names, if it names
        one). An empty answer means the branch requires no checks.

        Raises:
            PullRequestUnreadable: If the names or the results cannot be read.
        """
        required = self.required_checks(ref, found.base_branch)
        if not required:
            return {}
        reports = self.reports(ref, found.head_sha)
        results: dict[str, str | None] = {}
        for check in required:
            result = _result_of(check, reports)
            results[check.name] = _worst([result, results.get(check.name, result)])
        return results


def _member(answer: Any, key: str) -> Any:
    """One key of an object answer; None when the answer is no object."""
    return answer.get(key) if isinstance(answer, dict) else None


def _text(value: Any) -> str:
    """A non-empty string, or TypeError: the answer has not the expected shape."""
    if not isinstance(value, str) or not value:
        message = f"not a name: {value!r}"
        raise TypeError(message)
    return value


def _list(value: Any) -> list[Any]:
    """A list, or TypeError: the answer has not the expected shape."""
    if not isinstance(value, list):
        message = f"not a list: {value!r}"
        raise TypeError(message)
    return value


def _app(value: Any) -> int | None:
    """An app id of a rule; None and -1 mean any app."""
    if value is None or value == -1:
        return None
    if not isinstance(value, int):
        message = f"not an app id: {value!r}"
        raise TypeError(message)
    return value


def _ruleset_checks(rules: list[Any]) -> list[RequiredCheck]:
    """What the rulesets of the branch require."""
    return [RequiredCheck(_text(check["context"]), _app(check.get("integration_id")))
            for rule in rules if _text(rule["type"]) == "required_status_checks"
            for check in _list(rule["parameters"]["required_status_checks"])]


def _protected_checks(info: Any) -> list[RequiredCheck]:
    """What classic protection requires, as the branch endpoint shows it.

    Raises:
        KeyError, TypeError, AttributeError: If the answer does not say; the caller turns
            these into PullRequestUnreadable.
    """
    if "protection" not in info and info["protected"] is False:
        return []
    checks = info["protection"]["required_status_checks"]
    if checks.get("enforcement_level") == "off":
        return []
    found = [RequiredCheck(_text(item["context"]), _app(item.get("app_id")))
             for item in _list(checks.get("checks", []))]
    listed = {check.name for check in found}
    found += [RequiredCheck(_text(name)) for name in _list(checks.get("contexts", []))
              if name not in listed]
    return found


def _newest_runs(runs: list[Any]) -> list[Report]:
    """The check runs, a re-run (same name, app and suite) replacing the older one."""
    newest: dict[tuple[str, Any, Any], tuple[int, list[Report]]] = {}
    for run in runs:
        app = (run.get("app") or {}).get("id")
        key = (_text(run["name"]), app, (run.get("check_suite") or {}).get("id"))
        number = run.get("id") or 0
        result = _text(run["conclusion"]) if run["status"] == "completed" else None
        report = Report(key[0], app, False, result, number, run["status"] == "queued")
        known = newest.get(key)
        if known is None or number > known[0]:
            newest[key] = number, [report]
        elif number == known[0]:
            known[1].append(report)
    return [report for _, reports in newest.values() for report in reports]


def _severity(result: str) -> int:
    """How bad a finished result is; anything unknown counts as failed."""
    return {"success": 0, "neutral": 1, "skipped": 1}.get(result, 2)


def _worst(results: Iterable[str | None]) -> str | None:
    """The result that counts: unfinished if any is, else the worst; None for none at all."""
    found = list(results)
    if not found or None in found:
        return None
    return max((result for result in found if result is not None), key=_severity)


def _result_of(check: RequiredCheck, reports: list[Report]) -> str | None:
    """One required check's result among the reports of its commit."""
    named = [report for report in reports if report.name == check.name]
    if check.app_id is not None:
        # A status does not say its app: it can turn the check red, never satisfy it.
        named = [report for report in named
                 if report.is_status or report.app_id == check.app_id]
        if all(report.is_status for report in named):
            return None
    return _worst(report.result for report in named)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: The one reading of a pull request. (#DK-900b-1-i)
# - 2026-12-26 [python-coder]: The reports of a commit are public, with their id and whether
#   they are queued. (#DK-900e-1-iii)
# ====================================================================
