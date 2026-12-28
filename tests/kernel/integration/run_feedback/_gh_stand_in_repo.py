"""
MODULE: tests.kernel.integration.run_feedback._gh_stand_in_repo
GOAL: The part of the one GitHub stand-in (_gh_stand_in.py) that serves a bare repository: several
    pull requests, `gh pr merge`, and what somebody else does to a pull request meanwhile.
BUSINESS CONTEXT: BO-4600i-1-vii. A merge must be observable from outside the run: which pull
    request, which commit, which method, and whether main really moved.
ARCHITECTURE: Not a test module and not a second stand-in; _gh_stand_in.py loads it by its path,
    because it is itself loaded by path. Standard library only.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any


def _git(bare: str, *args: str) -> str:
    done = subprocess.run(["git", "--git-dir", bare, "-c", "user.name=GitHub", "-c",
                           "user.email=github@example.invalid", *args],
                          capture_output=True, encoding="utf-8", check=True)
    return done.stdout.strip()


def chosen(state: dict, number: str | None) -> dict | None:
    """The state as it looks for one pull request; None for a number there is none of."""
    if not state.get("origin"):
        return state
    number = str(number or state["number"]).rstrip("/").rsplit("/", 1)[-1]
    pull = state["pulls"].get(number)
    if pull is None:
        return None
    head = pull.get("head") or _git(state["origin"], "rev-parse", f"refs/heads/{pull['branch']}")
    return {**state, "number": int(number), "pr_state": pull["state"], "head": head,
            "branch": pull["branch"], "conflict": pull.get("conflict", False),
            "base": pull.get("base", "main")}


def _served(state: dict, number: int | str) -> dict:
    """`chosen` for a pull request the test knows there is."""
    found = chosen(state, str(number))
    assert found is not None, f"there is no pull request {number}"
    return found


def own(state: dict) -> dict:
    """The run's own pull request."""
    return _served(state, state.get("number", ""))


def logged_in(state: dict, argv: list[str]) -> bool:
    """Whether the account `--user` names has a login; every one has while none are listed."""
    named = argv[argv.index("--user") + 1] if "--user" in argv else None
    return named is None or state.get("accounts") is None or named in state["accounts"]


def switch(state: dict, argv: list[str], saved_at: Path) -> tuple[int, str]:
    """`gh auth switch`."""
    if not logged_in(state, argv):
        return 1, "not logged in to that account"
    if "--user" in argv and not state.get("switch_does_nothing"):
        state["active"] = argv[argv.index("--user") + 1]
        saved_at.write_text(json.dumps(state), encoding="utf-8")
    return 0, ""


def _commit_on(state: dict, branch: str) -> None:
    """Somebody else pushes one more commit on the branch."""
    bare, ref = state["origin"], f"refs/heads/{branch}"
    made = _git(bare, "commit-tree", f"{ref}^{{tree}}", "-p", ref, "-m", "pushed by somebody else")
    _git(bare, "update-ref", ref, made)


def _asked(argv: list[str]) -> tuple[list[str], dict[str, str]] | None:
    """The pull requests and options `pr merge` names; None for a flag there is none of."""
    options: dict[str, str] = {}
    named: list[str] = []
    rest = [part for arg in argv[2:] for part in (arg.split("=", 1) if arg[:2] == "--" else [arg])]
    while rest:
        item = rest.pop(0)
        if item in ("--merge", "--squash", "--rebase"):
            options["method"] = item[2:] if "method" not in options else "two methods"
        elif item in ("--match-head-commit", "--repo", "-R", "--subject", "--body") and rest:
            options[item] = rest.pop(0)
        elif item.startswith("-"):
            return None
        else:
            named.append(item)
    return named, options


def _refused(state: dict, pull: dict, options: dict[str, str], head: str) -> str | None:
    """Why GitHub does not merge; None when it does, or has already."""
    if options.get("--match-head-commit", head) != head:
        return "GraphQL: Head branch was modified. Review and try the merge again."
    if state["on_merge"] == "leak_fail":
        return f"HTTP 401: Bad credentials (Authorization: token {state['secret']})"
    if pull["state"] == "CLOSED":
        return "GraphQL: Pull request is closed (mergePullRequest)"
    if pull.get("conflict"):
        return "Pull request is not mergeable: the merge commit cannot be cleanly created."
    return None


def merge(state: dict, argv: list[str], saved_at: Path) -> tuple[int, str]:
    """`gh pr merge`: the one writing call, only with a bare repository to merge into."""
    asked = _asked(argv)
    named, options = asked or ([], {})
    number = str(named[0] if named else state["number"]).rsplit("/", 1)[-1]
    pull = state["pulls"].get(number)
    if pull is None or options.get("method") in (None, "two methods"):
        return 1, f"cannot merge: {' '.join(argv)}"
    if state["on_merge"] == "move_head":
        _commit_on(state, pull["branch"])
    head = _served(state, number)["head"]
    refused = _refused(state, pull, options, head)
    if refused:
        return 1, refused
    if pull["state"] == "MERGED" or state["on_merge"] == "false_success":
        return 0, ""
    return _carry_out(state, int(number), head, options, saved_at)


def _carry_out(state: dict, number: int, head: str, options: dict[str, str],
               saved_at: Path) -> tuple[int, str]:
    """What an accepted `pr merge` does: queue, or move the target branch; then the reply."""
    how = state["on_merge"]
    if state.get("queue") == "enabled":
        state["queued"] = [*state.get("queued", []), number]
    elif how != "vanish_unmerged":
        pull = state["pulls"][str(number)]
        _git(state["origin"], "update-ref", f"refs/heads/{pull.get('base') or 'main'}", head)
        pull.update(state="MERGED", head=head)
        state["merges"].append({"number": number, "method": options["method"],
                                "match_head": options.get("--match-head-commit")})
    if how in ("vanish", "vanish_unmerged"):
        state["unreadable"] = True
    saved_at.write_text(json.dumps(state), encoding="utf-8")
    if how in ("lose_reply", "vanish", "vanish_unmerged"):
        return 1, "HTTP 502: Bad Gateway (https://api.github.invalid/graphql)"
    return 0, f"Merged pull request #{number}"


def queue(state: dict, argv: list[str]) -> tuple[int, str]:
    """The one GraphQL question: does the target branch use a merge queue, is the request in it."""
    number = next((item.split("=", 1)[1] for item in argv if item.startswith("number=")), "")
    if number not in state["pulls"] or not any("isMergeQueueEnabled" in item for item in argv):
        return 1, "gh: the stand-in does not answer this GraphQL query"
    pull = {"isMergeQueueEnabled": state.get("queue") == "enabled",
            "isInMergeQueue": int(number) in state.get("queued", [])}
    return 0, json.dumps({"data": {"repository": {"pullRequest": pull}}})


def served(state: dict, argv: list[str], saved_at: Path) -> tuple[int, str] | None:
    """The calls only a served repository answers; None for every other one."""
    if argv[:1] == ["api"] and "graphql" in argv:
        return queue(state, argv)
    if argv[:2] == ["auth", "switch"]:
        return switch(state, argv, saved_at)
    if argv[:2] == ["pr", "merge"]:
        return merge(state, argv, saved_at)
    if argv[:2] == ["pr", "checks"]:
        return 1, "the stand-in of this test does not answer pr checks"
    return None


class Hosting:
    """What a test changes in a served repository; GitHub (in _gh_stand_in) is one."""

    state: Path

    def read(self) -> dict[str, Any]:
        return json.loads(self.state.read_text(encoding="utf-8"))

    def change(self, **values: Any) -> None:
        """Change single fields and keep the rest."""
        self.state.write_text(json.dumps({**self.read(), **values}), encoding="utf-8")

    def host_origin(self, bare: Path, *, host: str, number: int,
                    branches: dict[int, str]) -> None:
        """Serve the pull requests of a bare repository; `number` is the run's own."""
        self.change(origin=str(bare), host=host, number=number, on_merge=None, merges=[],
                    pulls={str(n): {"branch": b, "state": "OPEN"} for n, b in branches.items()})

    def pull(self, number: int) -> dict[str, Any]:
        """State, branch and newest commit of one pull request of the bare repository."""
        found = _served(self.read(), number)
        return {"state": found["pr_state"], "branch": found["branch"], "head": found["head"]}

    def merged_elsewhere(self, number: int) -> None:
        state = self.read()
        head = _served(state, number)["head"]
        _git(state["origin"], "update-ref", "refs/heads/main", head)
        state["pulls"][str(number)].update(state="MERGED", head=head)
        self.state.write_text(json.dumps(state), encoding="utf-8")

    def closed_elsewhere(self, number: int) -> None:
        self._set(number, state="CLOSED")

    def reopened(self, number: int) -> None:
        self._set(number, state="OPEN")

    def retarget(self, number: int, base: str) -> None:
        """Somebody gives the pull request another target branch."""
        bare = self.read()["origin"]
        if not _git(bare, "for-each-ref", f"refs/heads/{base}"):
            _git(bare, "update-ref", f"refs/heads/{base}", "refs/heads/main")
        self._set(number, base=base)

    def conflict(self, number: int) -> None:
        """The main line moved: the branch no longer merges cleanly."""
        self._set(number, conflict=True)

    def _set(self, number: int, **values: Any) -> None:
        state = self.read()
        state["pulls"][str(number)].update(values)
        self.state.write_text(json.dumps(state), encoding="utf-8")

    def push_commit(self, number: int) -> None:
        state = self.read()
        _commit_on(state, state["pulls"][str(number)]["branch"])
