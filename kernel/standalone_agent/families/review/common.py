"""
MODULE: kernel.standalone_agent.families.review.common
GOAL: What both review roles read the same way: a requirement by its id, and whether a named
    file may be sent at all.
BUSINESS CONTEXT: DK-700a-5. Git's folder, the install and the shipped deny rules' files never
    leave the process, and nothing outside the caller's read roots is opened.
ARCHITECTURE: Used at admission only. The path rules are the build pair's and the planning
    guard's; nothing here restates them.
"""

from __future__ import annotations

import re
from typing import Any

from kernel.observability.deny_globs import matches_deny_glob
from kernel.standalone_agent.errors import fail_admission
from kernel.standalone_agent.families.build_paths import is_plain_relative, resolves_as_written
from kernel.standalone_agent.families.planning import guard, store
from kernel.standalone_agent.families.planning.case import Gathering

_ID = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+")
_NEVER_SENT = frozenset({".git", ".leafcutter"})
#: Most characters of diff and file text sent to a review role.
SENT_CHARS = 600_000


def requirement(gathering: Gathering, ac_id: object, field: str) -> dict[str, Any]:
    """The one stored record of ``ac_id``, or an admission refusal naming the input ``field``."""
    if not isinstance(ac_id, str) or not _ID.fullmatch(ac_id):
        fail_admission(f"{field} {ac_id!r} is not a requirement id")
    matches = store.record_files(gathering.sources.workspace, f"{ac_id}.yaml")
    if len(matches) != 1:
        fail_admission(f"{field}: {ac_id} is stored {len(matches)} times (expected once)")
    return store.record(gathering.sources, matches[0])[1]


def check_sendable(gathering: Gathering, path: str, label: str) -> None:
    """Refuse a path that is not plainly inside the read roots or must never be sent.

    Args:
        gathering: The role's inputs and source reader.
        path: A workspace-relative POSIX path; the file does not have to exist.
        label: What named the path, for the refusal.

    Raises:
        AdmissionError: Naming the path and the rule it breaks.
    """
    workspace = gathering.sources.workspace
    if not is_plain_relative(path):
        fail_admission(f"{label} {path!r} is outside the workspace or not plainly written")
    denied = matches_deny_glob(path.casefold(), guard.deny_globs(gathering.install_root))
    if denied or _NEVER_SENT & set(path.casefold().split("/")):
        fail_admission(f"{label} {path!r} is protected and is never sent")
    if not resolves_as_written(workspace, path):
        fail_admission(f"{label} {path!r} resolves to another file")
    if not guard.within_roots(gathering.sources, path):
        fail_admission(f"{label} {path!r} is outside the read_roots")


def is_text(gathering: Gathering, path: str) -> bool:
    """True for an existing file that reads as UTF-8 text without a NUL byte."""
    file = gathering.sources.workspace / path
    if not file.is_file():
        return False
    try:
        data = file.read_bytes()
        data.decode("utf-8")
    except (OSError, UnicodeError):
        return False
    return b"\0" not in data


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: New module. (#DK-700a-5)
# ====================================================================
