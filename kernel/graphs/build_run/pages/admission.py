"""
MODULE: kernel.graphs.build_run.pages.admission
GOAL: Refuse a page run that could not finish, before anything is claimed or paid for.
BUSINESS CONTEXT: BO-3500e-3. Without the requirement's own waiver the done mark would refuse the
    page, and a page nothing links to could never pass the page check.
ARCHITECTURE: The rules on the requirement are build_pages.refusal, which admission applies again;
    the rest is the page check's own answer to what is known before the page exists.
"""

# criterion: BO-3500e-3
from __future__ import annotations

from pathlib import Path
from typing import Any

from kernel.graphs.build_run.pages.gate import page_answer
from kernel.graphs.build_run.request import StageStop
from kernel.graphs.build_run.state import RunEnv
from kernel.standalone_agent.families import build_pages

#: The record's fields a page run keeps beside those of a code run.
KEPT = ("doc_links", "test_required", "test_rationale")


def declared_page(node: str, workspace: Path, ac_id: str, record: dict[str, Any]) -> str:
    """Return the one page the requirement declares.

    Raises:
        StageStop: If it has no waiver or declares anything but one page.
    """
    refused = build_pages.refusal(workspace, record)
    if refused:
        code, why = refused
        raise StageStop(node, kind="admission", code=code, restartable=False,
                        remedy=f"{ac_id} ({record['assigned_agent']}): {why}")
    return build_pages.declared_paths(record)[0]


def reachable(env: RunEnv, node: str, workspace: Path, ac_id: str, page: str) -> None:
    """Refuse a page the page check would refuse whatever its author writes.

    Raises:
        StageStop: With the reasons of the check, or because it could not be made.
    """
    answer = page_answer(env, node, workspace, page, "--before-start")
    if answer["passed"] is not True:
        raise StageStop(node, kind="admission", code="page_check_would_fail", restartable=False,
                        remedy=f"{ac_id}: {'; '.join(answer['reasons'])}")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: New module. (#BO-3500e-3)
# ====================================================================
