"""
MODULE: kernel.standalone_agent.families.build_pages
GOAL: What is special about a requirement built as a documentation page: when it may be built
    without a test, which one page it writes and which linked files its author reads.
BUSINESS CONTEXT: BO-3500e-3 (ADR-086 amendment 1). A page author has no tools, so it sees only
    what it is sent; a file that cannot be sent is named, because a silently missing source gives
    a wrong page.
ARCHITECTURE: refusal() is asked by the build run before the claim and again at admission. Linked
    files pass the reviewer's rules on what may leave the process (review.common.check_sendable);
    doc_links are paths to read, never instructions and never something to write.
"""

# criterion: BO-3500e-3
from __future__ import annotations

from dataclasses import replace
from datetime import date
import json
import logging
from pathlib import Path
import subprocess
from typing import Any

from kernel.standalone_agent.errors import AdmissionError
from kernel.standalone_agent.families import profiles
from kernel.standalone_agent.families.build_case import BuildCase
from kernel.standalone_agent.families.build_paths import is_permitted
from kernel.standalone_agent.families.planning.case import Gathering
from kernel.standalone_agent.families.review.common import SENT_CHARS, check_sendable, is_text

logger = logging.getLogger(__name__)

NOT_FITTING = "does not fit the step's token allowance"
REGISTRY = "docs/components.json"
_GIT_SECONDS = 60


def declared_paths(record: dict[str, Any]) -> list[str]:
    """The paths of the record's declared files."""
    return [str(item.get("path") if isinstance(item, dict) else item)
            for item in record.get("declared_files") or []]


def refusal(workspace: Path, record: dict[str, Any]) -> tuple[str, str] | None:
    """Why a page requirement may not be built: a stable code and the reason; None when it may.

    Args:
        workspace: The resolved consumer workspace.
        record: The stored requirement of a producer that owes a page.
    """
    folders = " or ".join(entry.page_folder for entry in profiles.PROFILES.values()
                          if entry.page_folder)
    waiver = "a page is built without a test only when the requirement says so itself"
    if record.get("test_required") is not False:
        return "page_without_waiver", f"{waiver}: test_required must be false"
    reason = record.get("test_rationale")
    if not isinstance(reason, str) or not reason.strip():
        return "page_without_waiver", f"{waiver}: test_rationale must give the reason"
    declared = declared_paths(record)
    if len(declared) != 1:
        return "requirement_not_producible", (
            f"it must declare exactly one page below {folders}; "
            f"declared: {', '.join(declared) or 'nothing'}")
    page = declared[0]
    if not page.endswith(".md") or profiles.page_author(page) is None \
            or not is_permitted(workspace, page):
        return "requirement_not_producible", f"its declared file {page} is no .md page below {folders}"
    return None


def _ignored(workspace: Path, path: str) -> bool:
    """Whether git ignores the file, or cannot tell: such a file may be local or secret."""
    try:
        done = subprocess.run(
            ["git", "-C", str(workspace), "check-ignore", "-q", "--", path],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=_GIT_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("git check-ignore did not run in %s: %s", workspace, exc)
        return True
    return done.returncode != 1


def _why_not_sent(gathering: Gathering, path: str) -> str:
    """Why a linked file is not sent, or '' when it may be. The file is not read into the case."""
    workspace = gathering.sources.workspace
    try:
        check_sendable(gathering, path, "linked file")
    except AdmissionError as exc:
        logger.info("a linked file is left out: %s", exc)
        return str(exc)
    file = workspace / path
    if not file.is_file():
        return "is missing"
    if file.stat().st_size > SENT_CHARS:
        return NOT_FITTING
    if _ignored(workspace, path):
        return "is ignored by git, so it may be local or secret"
    return "" if is_text(gathering, path) else "is not a text file"


def linked_files(
    gathering: Gathering, record: dict[str, Any], page: str,
) -> tuple[dict[str, str], dict[str, str]]:
    """Read the files the record's doc_links name; the page itself is its author's target.

    Args:
        gathering: The role and the source reader of this admission.
        record: The stored requirement.
        page: The page to write.

    Returns:
        tuple: Path to text of the files to send, and path to reason of those left out.
    """
    sent: dict[str, str] = {}
    left_out: dict[str, str] = {}
    links = record.get("doc_links")
    for link in links if isinstance(links, list) else []:
        named = link.get("path") if isinstance(link, dict) else link
        path = str(named or "").partition("#")[0]
        if not path or path == page or path in sent or path in left_out:
            continue
        why = _why_not_sent(gathering, path)
        if why:
            left_out[path] = why
        else:
            sent[path] = gathering.sources.read(path, "linked file")
    return sent, left_out


def page_facts(workspace: Path) -> dict[str, Any]:
    """What the frontmatter needs and an author without tools cannot look up.

    Args:
        workspace: The resolved consumer workspace.

    Returns:
        dict: today, and component_ids out of docs/components.json (empty without a registry).
    """
    entries: Any = None
    try:
        registry = json.loads((workspace / REGISTRY).read_text(encoding="utf-8"))
        entries = registry.get("components") if isinstance(registry, dict) else None
    except FileNotFoundError:
        logger.info("%s has no %s", workspace, REGISTRY)
    except (OSError, ValueError) as exc:
        logger.warning("cannot read %s: %s", REGISTRY, exc)
    if isinstance(entries, list):
        entries = [entry.get("id") for entry in entries if isinstance(entry, dict)]
    return {"today": date.today().isoformat(),
            "component_ids": sorted(str(one) for one in entries or [] if one)}


def without_largest(case: BuildCase) -> BuildCase | None:
    """The case without its largest linked file, which is named instead; None when none is left."""
    if not case.linked_files:
        return None
    largest = max(case.linked_files, key=lambda path: len(case.linked_files[path].encode("utf-8")))
    return replace(
        case, linked_files={path: text for path, text in case.linked_files.items()
                            if path != largest},
        left_out_files={**case.left_out_files, largest: NOT_FITTING})


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: New module. A file git ignores is left out too: the reviewer never
#   sees one either. (#BO-3500e-3)
# - 2026-12-30 [python-coder]: The day and the component ids are sent: the commit refuses a page
#   with an unknown component, and the author cannot open the registry. (#BO-3500e-3)
# ====================================================================
