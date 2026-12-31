"""
MODULE: kernel.graphs.planning.workspace
GOAL: What the planning run does with its authoring workspace: its branch, the uncommitted
    changes of the two stores, taking a trial write back and where a new record belongs.
BUSINESS CONTEXT: DK-900d-1. Nothing is saved before its gate, and no run commits on main.
ARCHITECTURE: git is run with argument lists and no shell. restore() may only be called for a
    change set that began with clean stores: it discards every change below them.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import hashlib
import logging
from pathlib import Path
import re
import subprocess

import yaml

from kernel.graphs.planning.request import PlanningRefused

logger = logging.getLogger(__name__)

AC_ROOT = "docs/acceptance-criteria"
TRUTH_ROOT = "docs/product-truth"
STORES = (AC_ROOT, TRUTH_ROOT)
_PROTECTED_BRANCHES = ("main", "master")
_GIT_SECONDS = 300
_SLUG_LENGTH = 60


class GitFailed(RuntimeError):
    """A git command of the authoring workspace failed."""


def git(workspace: Path, *args: str) -> str:
    """Return the output of one git command in the workspace (GitFailed if it fails)."""
    try:
        done = subprocess.run(
            ["git", "-C", str(workspace), "-c", "core.quotepath=false", *args],
            capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
            timeout=_GIT_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("git %s did not run in %s: %s", args[0], workspace, exc)
        message = f"git {args[0]} could not run in {workspace}: {exc}"
        raise GitFailed(message) from exc
    if done.returncode != 0:
        message = f"git {args[0]} failed in {workspace}: {done.stderr.strip()[-400:]}"
        raise GitFailed(message)
    return done.stdout


def authoring_branch(workspace: Path) -> str:
    """Return the branch the workspace is on.

    Raises:
        PlanningRefused: If it is no git work tree, has no branch or is on main.
    """
    try:
        branch = git(workspace, "branch", "--show-current").strip()
    except GitFailed as exc:
        raise PlanningRefused(str(exc)) from exc
    if not branch or branch in _PROTECTED_BRANCHES:
        message = (f"the authoring workspace {workspace} is on "
                   f"{branch or 'no branch'}; a planning run never commits there")
        raise PlanningRefused(message)
    return branch


def git_config(workspace: Path, key: str) -> str:
    """Return a git setting of the workspace, empty if it is not set."""
    try:
        return git(workspace, "config", "--get", key).strip()
    except GitFailed as exc:  # git exits 1 for an unset key
        logger.debug("%s is not set in %s: %s", key, workspace, exc)
        return ""


def outside_changes(workspace: Path, allowed: Iterable[str]) -> list[str]:
    """Return the uncommitted store paths that are not among the allowed ones."""
    return sorted(set(store_changes(workspace)) - set(allowed))


def store_changes(workspace: Path) -> dict[str, str]:
    """Return each uncommitted path of the two stores with its two-letter git status."""
    out = git(workspace, "status", "--porcelain", "-z", "-uall", "--no-renames", "--", *STORES)
    return {entry[3:]: entry[:2] for entry in out.split("\0") if entry}


def read_text(path: Path) -> str | None:
    """Return a file's text with its line endings as they are, or None if it is absent."""
    try:
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError) as exc:
        logger.warning("cannot read %s: %s", path, exc)
        raise


def write_text(path: Path, text: str | None) -> None:
    """Write a file's exact text, or remove the file when the text is None."""
    try:
        if text is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    except OSError as exc:
        logger.warning("cannot write %s: %s", path, exc)
        raise


def digest(text: str | None) -> str | None:
    """Return the sha256 of a file text, or None for an absent file."""
    return None if text is None else hashlib.sha256(text.encode("utf-8")).hexdigest()


def fingerprint(text: str | None) -> str | None:
    """Return the digest of a file's text as git compares it: line endings do not count."""
    return None if text is None else digest(text.replace("\r\n", "\n"))


def committed_digest(workspace: Path, relative: str) -> str | None:
    """Return the git blob id of a path in HEAD, or None if HEAD does not hold it."""
    out = git(workspace, "ls-tree", "-z", "HEAD", "--", relative)
    return out.split("\t", 1)[0].split()[2] if out else None


def restore(workspace: Path, changes: Mapping[str, str]) -> None:
    """Take uncommitted store changes back: new files go, changed ones return to HEAD."""
    tracked = [path for path, status in changes.items() if status != "??"]
    for path, status in changes.items():
        if status != "??":
            continue
        target = workspace / path
        write_text(target, None)
        folder = target.parent
        while folder != workspace / AC_ROOT and folder != workspace / TRUTH_ROOT \
                and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent
    if tracked:
        git(workspace, "checkout", "-q", "HEAD", "--", *tracked)


def parent_id(record_id: str) -> str | None:
    """Return the structural parent of an AC id, or None for an L0."""
    if re.fullmatch(r"[A-Z][A-Z0-9]*(-[A-Z]+)?-\d+", record_id):
        return None
    if re.search(r"\d[a-z]+$", record_id):  # an L1: its letter follows the number
        return re.sub(r"[a-z]+$", "", record_id)
    return record_id.rpartition("-")[0]


def find_record(workspace: Path, record_id: str) -> Path | None:
    """Return the stored file of an AC id, or None."""
    return next(iter(sorted((workspace / AC_ROOT).rglob(f"{record_id}.yaml"))), None)


def _component_folder(workspace: Path, component: str) -> Path:
    """Return the folder the component's feature folders lie in."""
    named = workspace / AC_ROOT / component
    return named if named.is_dir() else workspace / AC_ROOT / component.replace("_", "-")


def place_records(workspace: Path, component: str, drafts: Mapping[str, str]) -> dict[str, str]:
    """Return the repository path of each drafted record.

    A stored record keeps its place. A new one goes beside its parent; a new L0 opens its own
    feature folder in the component's folder.

    Args:
        workspace: The authoring workspace.
        component: The component of the request.
        drafts: Record file name (`<id>.yaml`) to text.

    Returns:
        dict[str, str]: Repository-relative path to text.
    """
    placed: dict[str, Path] = {}
    result: dict[str, str] = {}
    for name in sorted(drafts, key=len):
        record_id = name.removesuffix(".yaml")
        path = find_record(workspace, record_id)
        if path is None:
            parent = parent_id(record_id)
            beside = None if parent is None else (
                placed.get(parent) or find_record(workspace, parent))
            if beside is None:
                title = str((yaml.safe_load(drafts[name]) or {}).get("title", ""))
                slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:_SLUG_LENGTH]
                folder = _component_folder(workspace, component) / "-".join(
                    part for part in (parent or record_id, slug.strip("-")) if part)
            else:
                folder = beside.parent
            path = folder / name
        placed[record_id] = path
        result[path.relative_to(workspace).as_posix()] = drafts[name]
    return result


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Branch guard, store changes, restore and record placement.
#   (#DK-900d-1)
# ====================================================================
