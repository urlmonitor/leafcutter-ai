"""
MODULE: tests.kernel.integration.run_feedback._gh_stand_in
GOAL: The one stand-in for GitHub of the run tests: a `gh` that answers from one JSON state file
    and logs every call. No network, no credentials.
BUSINESS CONTEXT: DK-900b-1-i, DK-900e-1-iii and BO-4600i-1-vii share this stand-in; a later record
    extends it, there is no second one.
    show(faults=...) makes an address fail: "upgrade" (403, plan lacks the feature), "missing"
    (404), "forbidden" (403, not the plan answer), "garbled" (no JSON), "null" or "empty" (a 200 of the wrong shape), "leak" (the error
    output echoes the token variables), "hang", or "orphan" (hangs and leaves a grandchild
    holding the pipes, which writes `<state>.survivor` if nothing kills it). A required name may
    be a dict with "integration_id" (rulesets) or "app_id" (classic protection); show(runs=...)
    adds check runs of given apps and suites ("status" for a queued one);
    show(commits={sha: checks}) gives single commits their own check runs. Lists are paged as GitHub pages them.
    A test that needs a real merge gives the stand-in a bare repository (GitHub.host_origin):
    then heads are read from it, several pull requests can be open, `pr merge` is answered and
    moves its main, `pr checks` is refused and on_merge(...) makes a merge misbehave:
    "move_head" (a commit arrives just before), "lose_reply" (merged, but gh exits 1) or
    "false_success" (exit 0, nothing merged) or "leak_fail" (fails and echoes `secret`, which is
    also what `auth token` returns). closed_elsewhere(n) and conflict(n) spoil a pull request.
    change(accounts=[...], active=...) limits the logins; switch_does_nothing=True keeps the
    active one. retarget(n, branch) gives a request another target and change(queue="enabled")
    puts a merge queue on it: `pr merge` then only queues (`queued`), and the GraphQL queue
    question says so. on_merge "vanish" (merged) and "vanish_unmerged" (not merged) lose the
    reply and leave GitHub unreadable until change(unreadable=False).
ARCHITECTURE: install() puts a `gh` first on PATH and turns every `gh` a Python process starts
    (this one through monkeypatch, its Python children through sitecustomize) into this file
    run as a script, so it works on Windows, where a shebang file is not found. It answers the
    reading calls: pr view, pr list, pr checks (only the checks that have reported, as gh does),
    auth, repo view and `api` for the pull request, the rulesets, the branch with its classic
    protection, check runs and statuses. Any other call, and every writing one but the merge
    above, exits 1.
    Not a test module; standard library only.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any


def _sibling() -> Any:
    """The repository part of this stand-in, which is loaded by path and so cannot import it."""
    path = Path(__file__).resolve().with_name("_gh_stand_in_repo.py")
    spec = importlib.util.spec_from_file_location("gh_stand_in_repo", path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    from tests.kernel.integration.run_feedback import _gh_stand_in_repo as repo
else:
    repo = _sibling()

STATE = "GH_STAND_IN_STATE"
SLUG = "shop/plants"
NUMBER = 301
URL = f"https://github.com/{SLUG}/pull/{NUMBER}"


APP = 15368
_TOKEN_VARIABLES = (
    "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN")


def _named(entry: Any, key: str = "context") -> dict[str, Any]:
    return dict(entry) if isinstance(entry, dict) else {key: entry}


def _required(state: dict) -> list[str]:
    return [_named(entry)["context"] for entry in (*state["rules"], *state["protection"])]


def _page(query: str, items: list) -> list:
    asked = dict(part.split("=", 1) for part in query.split("&") if "=" in part)
    size, page = int(asked.get("per_page", 30)), int(asked.get("page", 1))
    return items[(page - 1) * size:page * size]


def _rollup(names: dict[str, str]) -> list[dict[str, Any]]:
    return [{"__typename": "CheckRun", "name": name, "context": name,
             "status": "IN_PROGRESS" if result == "pending" else "COMPLETED",
             "conclusion": "" if result == "pending" else result.upper()}
            for name, result in names.items()]


def _view(state: dict) -> dict[str, Any]:
    conflict = state.get("conflict", False)
    merged = state["pr_state"] == "MERGED"
    number = state.get("number", NUMBER)
    return {
        "number": number, "url": f"https://{state.get('host', 'github.com')}/{SLUG}/pull/{number}", "state": state["pr_state"], "isDraft": False,
        "mergedAt": "2026-12-26T12:00:00Z" if merged else None,
        "closed": state["pr_state"] != "OPEN", "headRefOid": state["head"],
        "headRefName": state["branch"], "baseRefName": state.get("base", "main"), "mergeable": "CONFLICTING" if conflict else "MERGEABLE",
        "mergeStateStatus": "DIRTY" if conflict else "CLEAN", "title": "feat: build",
        "mergeCommit": {"oid": "f" * 40} if merged else None,
        "statusCheckRollup": _rollup(state["checks"]),
    }


def _api(state: dict, path: str) -> Any:
    path, _, query = path.partition("?")
    path = path.strip("/")
    parts = path.split("/")
    if parts[0] != "repos" or len(parts) < 3:
        return None
    rest = "/".join(parts[3:])
    if not rest:
        return {"full_name": SLUG, "default_branch": "main"}
    if len(parts) == 5 and parts[3] == "pulls":
        pull = repo.chosen(state, parts[4])
        if pull is None or parts[4] != str(pull.get("number", NUMBER)):
            return None
        view = _view(pull)
        return {"number": view["number"], "html_url": view["url"], "merged": view["state"] == "MERGED",
                "merged_at": view["mergedAt"], "mergeable": view["mergeable"] == "MERGEABLE",
                "state": "open" if view["state"] == "OPEN" else "closed",
                "head": {"sha": pull["head"], "ref": pull["branch"]}, "base": {"ref": pull.get("base", "main")}}
    if rest.startswith("commits/"):
        return _commit(state, rest, query)
    return _branch(state, rest, query)


def _branch(state: dict, rest: str, query: str) -> Any:
    """The rulesets of the branch, or the branch with its classic protection."""
    if rest.startswith("rules/branches/"):
        # One rule per name, so a long list comes in several pages.
        return _page(query, [
            {"type": "required_status_checks",
             "parameters": {"required_status_checks": [_named(entry)]}}
            for entry in state["rules"]])
    if rest.startswith("branches/") and not rest.endswith("/protection"):
        names = [_named(entry)["context"] for entry in state["protection"]]
        return {"name": "main", "protected": bool(names), "commit": {"sha": "e" * 40},
                "protection": {"enabled": bool(names), "required_status_checks": {
                    "enforcement_level": "non_admins" if names else "off", "contexts": names,
                    "checks": [_named(entry) for entry in state["protection"]]}}}
    return None


def _commit(state: dict, rest: str, query: str) -> Any:
    """What one commit reports: check runs and commit statuses."""
    if rest.endswith("/check-runs"):
        checks = state["commits"].get(rest.split("/")[1], state["checks"])
        runs = [{"name": item["name"], "status": item["status"].lower(),
                 "conclusion": item["conclusion"].lower() or None, "app": {"id": APP}}
                for item in _rollup(checks)]
        runs += [{"id": run.get("id", 0), "name": run["name"],
                  "status": "completed" if run["conclusion"]
                  else run.get("status", "in_progress"),
                  "conclusion": run["conclusion"], "app": {"id": run.get("app", APP)},
                  "check_suite": {"id": run.get("suite", 1)}} for run in state["runs"]]
        return {"total_count": len(runs), "check_runs": _page(query, runs)}
    if rest.endswith("/status"):
        statuses = [{"context": name, "state": result}
                    for name, result in state["statuses"].items()]
        return {"state": "pending", "total_count": len(statuses),
                "statuses": _page(query, statuses)}
    return [] if rest.endswith("/statuses") else None


def _fields(argv: list[str], answer: dict[str, Any]) -> dict[str, Any] | None:
    """The fields `--json a,b` names; None for a field this stand-in does not know."""
    if "--json" not in argv:
        return None
    names = argv[argv.index("--json") + 1].split(",")
    return {name: answer[name] for name in names} if set(names) <= set(answer) else None


_UPGRADE = ("Upgrade to GitHub Pro or make this repository public to enable this feature. "
            "(HTTP 403)")


def _fault(state: dict, argv: list[str]) -> tuple[int, str] | None:
    """The configured failure of the first address this call names."""
    line = " ".join(argv)
    kind = next((kind for part, kind in state["faults"].items() if part in line), None)
    if kind == "orphan":
        survivor = str(Path(os.environ[STATE]).with_suffix(".survivor"))
        subprocess.Popen([sys.executable, "-c", "import sys,time; time.sleep(25); "
                          "open(sys.argv[1], 'w').write('alive')", survivor])
    if kind in ("hang", "orphan"):
        time.sleep(40)
    leaked = " ".join(os.environ.get(name, "") for name in _TOKEN_VARIABLES)
    return {None: None, "upgrade": (1, f"gh: {_UPGRADE}"), "garbled": (0, "<html>oops"),
            "missing": (1, "gh: Not Found (HTTP 404)"), "null": (0, "null"),
            "forbidden": (1, "gh: Resource not accessible by integration (HTTP 403)"),
            "empty": (0, "{}"), "leak": (1, f"gh: bad credentials {leaked}"),
            "hang": (1, "hung"), "orphan": (1, "hung")}[kind]


def _answer(state: dict, argv: list[str]) -> tuple[int, str]:
    fault = _fault(state, argv)
    if fault is not None:
        return fault
    if state["unreadable"]:
        return 1, "HTTP 502: Bad Gateway (https://api.github.com)"
    if argv[:2] == ["auth", "status"]:
        host = state.get("host", "github.com")
        return 0, f"{host}\n  Logged in to {host} account " \
                  f"{state.get('active', 'stand-in')} (keyring)\n  - Active account: true\n"
    if argv[:2] == ["auth", "token"]:
        if not repo.logged_in(state, argv):
            return 1, "no oauth token found for that account"
        return 0, f"{state.get('secret', 'stand-in-token')}\n"
    if state.get("origin"):
        hosted = repo.served(state, argv, Path(os.environ[STATE]))
        if hosted is not None:
            return hosted
    if "--jq" in argv or "-q" in argv or "-X" in argv or "--method" in argv or "-f" in argv:
        return 1, "the stand-in answers plain reading calls only"
    found = _read(state, argv)
    if found is None:
        return 1, f"HTTP 404: Not Found (the stand-in does not answer: {' '.join(argv)})"
    return 0, json.dumps(found)


def _read(state: dict, argv: list[str]) -> Any:
    """The answer of one reading call; None when the stand-in has none."""
    found: Any = None
    if argv[:2] == ["pr", "view"]:
        named = argv[2] if len(argv) > 2 and not argv[2].startswith("-") else None
        chosen = repo.chosen(state, named)
        found = None if chosen is None else _fields(argv, _view(chosen))
    elif argv[:2] == ["pr", "list"]:
        one = _fields(argv, _view(repo.own(state)))
        found = None if one is None else [one]
    elif argv[:2] == ["repo", "view"]:
        found = _fields(argv, {"nameWithOwner": SLUG, "defaultBranchRef": {"name": "main"}})
    elif argv[:2] == ["pr", "checks"]:
        found = [{"name": name, "state": result.upper(), "link": URL,
                  "bucket": {"success": "pass", "pending": "pending"}.get(result, "fail")}
                 for name, result in state["checks"].items()
                 if "--required" not in argv or name in _required(state)]
    elif argv[:1] == ["api"]:
        paths = [item for item in argv[1:] if item.strip("/").startswith("repos/")]
        found = _api(state, paths[0]) if paths else None
    return found


def main(argv: list[str]) -> int:
    path = Path(os.environ[STATE])
    state = json.loads(path.read_text(encoding="utf-8"))
    # Logged first: a call that hangs and is killed was made all the same.
    with open(path.with_suffix(".environments"), "a", encoding="utf-8") as log:
        log.write(json.dumps({name: os.environ.get(name) for name in _TOKEN_VARIABLES}) + "\n")
    code, text = _answer(state, argv)
    with open(path.with_suffix(".calls"), "a", encoding="utf-8") as log:
        log.write(json.dumps(
            {"argv": argv, "exit": code, "token": os.environ.get("GH_TOKEN")}) + "\n")
    (sys.stdout if code == 0 else sys.stderr).write(text + "\n")
    return code


def redirect(patch: Any = None) -> None:
    """Make every `gh` this process starts run this file."""
    real = subprocess.Popen.__init__

    def start(self: Any, args: Any, *rest: Any, **options: Any) -> None:
        if isinstance(args, (list, tuple)) and args \
                and Path(str(args[0])).stem.lower() == "gh":
            args = [sys.executable, "-B", str(Path(__file__).resolve()),
                    *[str(item) for item in args[1:]]]
            options.pop("executable", None)
        real(self, args, *rest, **options)

    (patch.setattr if patch else setattr)(subprocess.Popen, "__init__", start)


class GitHub(repo.Hosting):
    """What the stand-in of one test currently shows."""

    def __init__(self, state: Path) -> None:
        self.state = state

    def show(self, *, pr_state: str = "OPEN", head: str = "a" * 40, branch: str = "main",
             rules: tuple | list = (), protection: tuple | list = (),
             checks: dict[str, str] | None = None, unreadable: bool = False,
             statuses: dict[str, str] | None = None,
             faults: dict[str, str] | None = None,
             runs: tuple | list = (),
             commits: dict[str, dict[str, str]] | None = None) -> None:
        self.state.write_text(json.dumps({
            "pr_state": pr_state, "head": head, "branch": branch, "rules": list(rules),
            "protection": list(protection), "checks": checks or {},
            "unreadable": unreadable, "statuses": statuses or {},
            "faults": faults or {}, "runs": list(runs),
            "commits": commits or {}}), encoding="utf-8")

    def _log(self) -> list[dict[str, Any]]:
        log = self.state.with_suffix(".calls")
        if not log.is_file():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    def calls(self) -> list[list[str]]:
        return [entry["argv"] for entry in self._log()]

    def tokens(self) -> list[str | None]:
        """The GH_TOKEN each call ran with."""
        return [entry["token"] for entry in self._log()]

    def environments(self) -> list[dict[str, str | None]]:
        """The token variables each call ran with."""
        log = self.state.with_suffix(".environments")
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def install(patch: Any, base: Path) -> GitHub:
    """Put the stand-in in front of GitHub for this test; it starts with an open pull request."""
    here = Path(__file__).resolve()
    tools = base / "gh-stand-in"
    (tools / "config").mkdir(parents=True, exist_ok=True)
    script = tools / "gh"
    script.write_text(f'#!/bin/sh\nexec "{sys.executable}" -B "{here}" "$@"\n',
                      encoding="utf-8", newline="\n")
    script.chmod(0o755)
    (tools / "gh.cmd").write_text(f'@"{sys.executable}" -B "{here}" %*\n', encoding="utf-8")
    (tools / "sitecustomize.py").write_text(
        "import importlib.util\n"
        f"spec = importlib.util.spec_from_file_location('gh_stand_in', {str(here)!r})\n"
        "module = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(module)\n"
        "module.redirect()\n", encoding="utf-8")
    for name, first in (("PATH", tools), ("PYTHONPATH", tools)):
        parts = [part for part in os.environ.get(name, "").split(os.pathsep) if part]
        if str(first) not in parts:
            patch.setenv(name, os.pathsep.join([str(first), *parts]))
    patch.setenv(STATE, str(tools / "github.json"))
    patch.setenv("GH_CONFIG_DIR", str(tools / "config"))  # a missed redirect has no login
    for name in _TOKEN_VARIABLES:
        patch.delenv(name, raising=False)
    redirect(patch)
    github = GitHub(tools / "github.json")
    if not github.state.is_file():
        github.show()
    return github


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
