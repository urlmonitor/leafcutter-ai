"""
MODULE: kernel.standalone_agent.families.declared_files
GOAL: Judge the files the planned requirements declare: what is missing and what is forbidden.
BUSINESS CONTEXT: DK-900d-1-viii. Without files the test designer cannot ground a design: a
    planning run passed on such a requirement and failed after two more paid calls.
ARCHITECTURE: Pure functions over the records an answer proposes and the workspace. Which change
    needs files follows section 2.2b of the it-po role: every record that edits or creates code or
    docs. A record that does not say what it changes is judged by its builder. Which new file no
    author may write is said by build_demands; a person cannot settle that by naming files.
"""

# criterion: DK-900d-1-vi
# criterion: DK-900d-1-viii
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from kernel.standalone_agent.errors import fail_output_rejected, fail_unsettled
from kernel.standalone_agent.families.build_demands import declared_faults
from kernel.standalone_agent.families.build_paths import is_plain_relative
from kernel.standalone_agent.families.profiles import producer_of

#: The kinds of change (change_target) that edit or create files of the project. The others,
#: infrastructure, model and dependency, may lie outside it.
_IN_FILES = frozenset({"code", "schema", "ui", "pipeline", "config", "prompt", "docs"})


def _changes_files(record: Mapping[str, Any]) -> bool:
    """True when the requirement's change edits or creates code or documentation."""
    target = record.get("change_target")
    if not target:
        return producer_of(record.get("assigned_agent")) is not None
    return bool(_IN_FILES.intersection([target] if isinstance(target, str) else target))


def _not_there(workspace: Path, record: Mapping[str, Any]) -> list[str]:
    """The files declared as existing that are not in the workspace."""
    return [entry["path"] for entry in record.get("declared_files") or []
            if entry["state"] == "existing"
            and not (is_plain_relative(entry["path"]) and (workspace / entry["path"]).exists())]


def faults(workspace: Path, records: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """What is wrong with the files the records name, with the way out.

    Args:
        workspace: The project the requirements belong to.
        records: The proposed, schema-valid records by id.

    Returns:
        list[str]: One message for the records without files and one per record that declares a
            file that is not there; empty when nothing is wrong.
    """
    unnamed = [ac_id for ac_id, record in records.items()
               if _changes_files(record) and not record.get("declared_files")]
    found = [] if not unnamed else [
        f"{', '.join(unnamed)}: declared_files is missing, but the change edits or creates code "
        "or documentation. Name every file it changes: an existing one from the evidence "
        "(file_proposals, the records, the feedback), a new one with the state to_be_created"]
    for ac_id, record in records.items():
        gone = _not_there(workspace, record)
        if gone:
            found.append(
                f"{ac_id}: declared as existing, but not in the workspace: {', '.join(gone)}. "
                "Take the path from the evidence, or give a file the change creates the state "
                "to_be_created")
    return found


def check(
    workspace: Path, records: Mapping[str, Mapping[str, Any]], files: Mapping[str, str],
) -> None:
    """Refuse the answer for every wrong declaration at once.

    Args:
        workspace: The project the requirements belong to.
        records: The proposed, schema-valid records by id.
        files: The same records as the proposed files.

    Raises:
        OutputRejectedError: If a file is missing or may not be written. A person may settle it
            only when files are missing and none of the declared ones is forbidden.
    """
    forbidden = [f"{ac_id}: {fault}" for ac_id, record in records.items()
                 for fault in declared_faults(workspace, record)]
    missing = faults(workspace, records)
    if forbidden:
        fail_output_rejected("\n".join([*forbidden, *missing]))
    if missing:
        fail_unsettled("\n".join(missing), files)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: New module. (#DK-900d-1-viii)
# ====================================================================
