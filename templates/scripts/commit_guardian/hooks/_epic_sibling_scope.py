"""
MODULE: _epic_sibling_scope
GOAL: Return the files_touched that the OTHER tickets of a ticket's epic folder
    declare, so check-predone-scope can judge a done ticket on an epic branch on
    its own share of the branch diff (BP-1100e-4).
BUSINESS CONTEXT: Every ticket of an epic shares one branch, and the pre-done
    scope reconciliation compares each done ticket with the whole branch diff
    (origin/main...HEAD). Without this, ticket N of an epic had to list every
    earlier sibling's files under out_of_scope -- hundreds of lines by the end
    of a 39-ticket epic (2026-12-09), or the drive halted at each close. See
    TICKET-20261007-PredoneScopeIsPerTicketOnEpicBranches and
    KI-CG-20261014-predone-scope-unions-only-staged-tickets.
ARCHITECTURE: A sibling of check_files_touched_reconciliation.py in the
    commit_guardian hooks/ directory, which build_commit_guardian deploys
    verbatim with the rest of that tree. Kept out of the hook itself because the
    hook is over the file-size limit. Pure path logic plus one directory read;
    the frontmatter parser is handed in by the hook so there is one parser.
    Only files_touched counts: a sibling's out_of_scope disclaims a file, it
    does not claim one. The epic layouts are the two the ticket store uses,
    tickets/00_inbox/epics/EPIC-*/ and tickets/01_todo/EPIC-*/, each with a
    done/ subfolder (as check_doc_frontmatter.py names them). A ticket outside
    an epic folder has no siblings.

# DECISION HISTORY
# - 2026-12-09 [BP-1100e-4]: Initial implementation.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from pathlib import Path

_EPIC_FOLDER_RE = re.compile(r"^(tickets/(?:00_inbox/epics|01_todo)/EPIC-[^/]+)/(?:done/)?[^/]+\.md$")


def epic_folder_of(rel_path: str) -> str | None:
    """Return the repo-relative epic folder holding *rel_path*, or None.

    Args:
        rel_path: Repo-relative ticket path, either separator.

    Returns:
        ``tickets/<layout>/EPIC-<name>`` when the ticket sits directly in an epic
        folder or in its ``done/`` subfolder; None for any other ticket.
    """
    match = _EPIC_FOLDER_RE.match(rel_path.replace("\\", "/"))
    return match.group(1) if match else None


def epic_sibling_claims(
    rel_path: str, repo_root: str, files_touched_of: Callable[[str], list[str]]
) -> set[str]:
    """Return every path the tickets of *rel_path*'s epic declare in files_touched.

    Siblings are read from the working tree whatever their status and whether
    or not they are staged. An unreadable sibling is skipped with a WARNING.

    Args:
        rel_path: Repo-relative path of the staged done ticket.
        repo_root: Absolute repository root (empty string means the cwd).
        files_touched_of: The hook's parser: ticket text -> declared paths.

    Returns:
        The declared paths (as *files_touched_of* returns them); empty when the
        ticket is not in an epic folder.
    """
    folder = epic_folder_of(rel_path)
    if folder is None:
        return set()
    epic_dir = Path(repo_root or ".", folder)
    claimed: set[str] = set()
    for sibling in sorted([*epic_dir.glob("*.md"), *epic_dir.glob("done/*.md")]):
        try:
            text = sibling.read_text(encoding="utf-8")
        except OSError as exc:
            print(f"[check-predone-scope] WARNING: cannot read {sibling}: {exc} — skipping", file=sys.stderr)
            continue
        claimed.update(files_touched_of(text))
    return claimed
