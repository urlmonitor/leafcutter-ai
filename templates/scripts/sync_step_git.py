#!/usr/bin/env python3
"""
MODULE: sync_step_git
GOAL: Run git for the catch-up step from an argument list with no shell, in a scrubbed
    environment, and carry the step's early exits (Outcome / Refuse) as exceptions.
BUSINESS CONTEXT: BO-4500d-2-iii: a request to switch the workspace's commit checks off
    (SKIP, PRE_COMMIT_ALLOW_NO_CONFIG, core.hooksPath handed over through git's environment)
    must never reach git; it is dropped here and named so the answer can list it. BO-4500d-1:
    git never waits for input and its output does not depend on locale or user settings.
ARCHITECTURE: Stdlib only. Git() wraps subprocess with a bounded wait; every OS-level failure
    becomes a Refuse with a step_ code. Outcome is raised to end the call with a composed
    answer (status, code, reason, extra fields); Refuse is the status refused special case.

DECISION HISTORY:
  - 2026-12-21 [python-coder/BO-4500d-2-iii]: Created.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import NamedTuple

NET_TIMEOUT = 120
LOCAL_TIMEOUT = 600
_DROPPED = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT", "SKIP",
            "PRE_COMMIT_ALLOW_NO_CONFIG")
_NUMBERED = re.compile(r"^GIT_CONFIG_(KEY|VALUE)_\d+$")


class Outcome(Exception):  # noqa: N818 - an early exit carrying an answer, not an error
    """Ends the call with an answer: status, reason code, reason and extra answer fields."""

    def __init__(self, status: str, code: str | None, reason: str | None, **fields: object) -> None:
        super().__init__(f"{status} {code}")
        self.status, self.code, self.reason, self.fields = status, code, reason, fields


class Refuse(Outcome):
    """An Outcome whose status is refused."""

    def __init__(self, code: str, reason: str, **fields: object) -> None:
        super().__init__("refused", code, reason, **fields)


class Result(NamedTuple):
    """One finished git call."""

    rc: int
    out: str
    err: str


def scrubbed_env(source: dict | None = None) -> tuple[dict, list[str]]:
    """(environment for git, names of the check-skip requests that were dropped from it)."""
    env = dict(os.environ if source is None else source)
    ignored: list[str] = []
    for item in re.split(r"[,\s]+", env.get("SKIP", "")):
        if item and item not in ignored:
            ignored.append(item)
    if env.get("PRE_COMMIT_ALLOW_NO_CONFIG"):
        ignored.append("PRE_COMMIT_ALLOW_NO_CONFIG")
    hooks_requested = "hookspath" in env.get("GIT_CONFIG_PARAMETERS", "").lower()
    hooks_requested = hooks_requested or any(
        _NUMBERED.match(k) and "hookspath" in str(v).lower() for k, v in env.items())
    if hooks_requested:
        ignored.append("core.hooksPath")
    for name in list(env):
        if name in _DROPPED or _NUMBERED.match(name):
            del env[name]
    env.update({"LC_ALL": "C", "LANG": "C", "GIT_TERMINAL_PROMPT": "0", "GIT_EDITOR": "true", "GIT_PAGER": "cat",
                "GIT_MERGE_AUTOEDIT": "no", "GIT_ASKPASS": "true"})
    return env, ignored


class Git:
    """Runs git in one workspace with a fixed environment."""

    def __init__(self, cwd: str, env: dict) -> None:
        self.cwd, self.env = cwd, env

    def _argv(self, args: tuple) -> list[str]:
        """The full command: git, fixed settings, then *args*."""
        return ["git", "-c", "core.quotepath=off", "-c", "color.ui=false", "-c", "core.pager=cat", *args]

    def _spawn(self, args: tuple, timeout: int, net: bool, data: bytes | None, merge_err: bool):
        """Start git and return the finished process; OS failures become a Refuse."""
        stderr = subprocess.STDOUT if merge_err else subprocess.PIPE
        try:
            return subprocess.run(self._argv(args), cwd=self.cwd, env=self.env, input=data, stdout=subprocess.PIPE,
                                  stderr=stderr, check=False, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            code = "step_fetch_failed" if net else "step_vcs_error"
            raise Refuse(code, f"git {args[0]} ran out of its bounded wait of {timeout} seconds") from exc
        except OSError as exc:
            raise Refuse("step_vcs_error", f"git could not run: {exc}") from exc

    def run(self, *args: str, net: bool = False, merge_err: bool = False, data: str | None = None) -> Result:
        """Run git with text output."""
        raw = None if data is None else data.encode("utf-8", "surrogateescape")
        proc = self._spawn(args, NET_TIMEOUT if net else LOCAL_TIMEOUT, net, raw, merge_err)
        return Result(proc.returncode, _text(proc.stdout), _text(proc.stderr))

    def run_bytes(self, *args: str, data: bytes | None = None) -> tuple[int, bytes, str]:
        """Run git with raw stdout (for blobs and patches): (return code, stdout bytes, stderr text)."""
        proc = self._spawn(args, LOCAL_TIMEOUT, False, data, False)
        return proc.returncode, proc.stdout or b"", _text(proc.stderr)

    def ok(self, *args: str, net: bool = False) -> str:
        """Run git; return stripped stdout, or raise Refuse(step_vcs_error) quoting git's complaint."""
        res = self.run(*args, net=net)
        if res.rc != 0:
            raise Refuse(classify(res.err), f"git {args[0]} failed: {_tail(res.err or res.out)}")
        return res.out.strip()


def _text(raw: bytes | None) -> str:
    """Decode git output, keeping undecodable bytes reversible."""
    return (raw or b"").decode("utf-8", "surrogateescape")


def _tail(text: str, limit: int = 600) -> str:
    """The last *limit* characters of *text*, stripped (a bounded quote of git's complaint)."""
    return text.strip()[-limit:]


def classify(stderr: str) -> str:
    """The step_ code for a failed git call: a held index lock, else a plain vcs error."""
    if "index.lock" in stderr or "Unable to create" in stderr and ".lock" in stderr:
        return "step_index_locked"
    return "step_vcs_error"


def quote(text: str, limit: int = 600) -> str:
    """A bounded, single-purpose quote of git's output for a reason."""
    return _tail(text, limit)


def resolve(path: str | None) -> str:
    """Absolute form of a --workspace value (the current directory when None)."""
    return str(Path(path or ".").resolve())
