#!/usr/bin/env python3
"""
MODULE: sync_step_checks
GOAL: Small pure-ish helpers of the catch-up step: command-line parsing, the words of each
    answer's reason, reading a failed check's name and failing files from its output, and the
    check-source paths a merge brings in.
BUSINESS CONTEXT: Kept apart from sync_with_main.py so the orchestration stays short and every
    wording or parsing rule has one home (BO-4500d-1: the reasons are plain words a person or a
    graph node can act on; BO-4500d-1-iii: the step lists changed check sources, never rebuilds).
ARCHITECTURE: Stdlib only. Functions here either take plain values or a Git handle; none writes
    to the repository.

DECISION HISTORY:
  - 2026-12-21 [python-coder/BO-4500d-1]: Created.
"""

from __future__ import annotations

import re

from sync_step_git import Git, Refuse, quote

USAGE = "usage: sync_with_main.py [--workspace DIR]"
_HOOK_ID = re.compile(r"^- hook id: (\S+)", re.M)
_GIT_ERROR = re.compile(r"^(fatal|error): ", re.M)
_TOKEN = re.compile(r"[^\s:'\"()<>,;]+")


def parse_args(argv: list[str]) -> tuple[str | None, bool, str | None]:
    """(workspace, help requested, first unknown option or None); only --workspace and --help exist."""
    workspace, wants_help, unknown = None, False, None
    items = list(argv)
    while items:
        token = items.pop(0)
        if token in ("--help", "-h"):
            wants_help = True
        elif token == "--workspace" and items:
            workspace = items.pop(0)
        elif token.startswith("--workspace="):
            workspace = token.split("=", 1)[1]
        elif unknown is None:
            unknown = token
    return workspace, wants_help, unknown


def short_list(items: list[str], limit: int = 8) -> str:
    """A comma-separated list, cut after *limit* names."""
    shown = ", ".join(items[:limit])
    return shown + (f" and {len(items) - limit} more" if len(items) > limit else "")


def describe_entries(entries: list[dict]) -> str:
    """'path (N lines)' for each lost file, for a reason."""
    return short_list([f"{e['path']} ({e['deleted_lines']} lines)" if e["deleted_lines"] != "binary"
                       else f"{e['path']} (binary)" for e in entries])


def untracked_clash(stderr: str) -> list[str]:
    """Paths git lists as untracked files its merge would overwrite (empty when it is a different failure)."""
    if "untracked working tree files would be overwritten" not in stderr:
        return []
    return [line.strip() for line in stderr.splitlines() if line.startswith("\t")]


def hook_name(output: str) -> str:
    """The failing check's id from pre-commit style output, else the git hook's name."""
    found = _HOOK_ID.search(output)
    return found.group(1) if found else "pre-commit"


def is_check_failure(output: str) -> bool:
    """True when a failed `git commit` was a check refusing it rather than git itself failing."""
    return "- hook id:" in output or not _GIT_ERROR.search(output)


def failing_files(git: Git, output: str) -> list[str]:
    """Tracked paths the failing check's output names, in order of first mention."""
    tokens = list(dict.fromkeys(_TOKEN.findall(output)))
    if not tokens:
        return []
    res = git.run("ls-files", "-z")
    tracked = set(res.out.split("\0")) if res.rc == 0 else set()
    return [token for token in tokens if token in tracked]


def check_sources(git: Git, tip: str, locations: list[str]) -> list[str]:
    """Paths the merge brings in from the shared line under a configured check-source location."""
    base = git.run("merge-base", "HEAD", tip)
    if not locations or base.rc != 0 or not base.out.strip():
        return []
    res = git.run("--literal-pathspecs", "diff", "--name-only", "-z", base.out.strip(), tip, "--", *locations)
    if res.rc != 0:
        raise Refuse("step_vcs_error", f"The changed check sources could not be listed: {quote(res.err)}")
    return sorted({path for path in res.out.split("\0") if path})
