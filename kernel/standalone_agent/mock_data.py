"""
MODULE: kernel.standalone_agent.mock_data
GOAL: Confirm the assignment's linked mock_data dataset is a real, self-consistent, readable
    file inside the caller's granted read_roots before any specialist starts.
BUSINESS CONTEXT: DK-700a-1 lists the linked catalog (mock_data) among the required source
    references a validated assignment must carry; a dataset file that does not itself declare
    the requested id is a mismatched reference, not a missing one, and must refuse the same way.
ARCHITECTURE: Reads only docs/product-truth/mock-data/<mock_data>.mock.json through
    kernel.standalone_agent.paths' containment checks; the read is charged to the run's
    ReadLedger, since it is a workspace-content read within the granted role_policy.read_roots.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from kernel.standalone_agent.errors import fail_admission
from kernel.standalone_agent.paths import ensure_within_read_roots, resolve_in_workspace
from kernel.standalone_agent.read_budget import ReadLedger

_MOCK_DATA_RELATIVE_TEMPLATE = "docs/product-truth/mock-data/{mock_data}.mock.json"


def resolve_mock_data(
    workspace: Path, mock_data: str, read_roots: list[str], ledger: ReadLedger,
) -> dict[str, Any]:
    """Resolve, read and self-check the mock_data dataset file named by the assignment.

    Args:
        workspace: The consumer workspace root (already resolved).
        mock_data: The mock_data id (e.g. 'fern-and-fig/catalog').
        read_roots: The role_policy.read_roots the caller granted for this run.
        ledger: The run's read budget; charged once for this file.

    Returns:
        dict: The parsed mock_data document.

    Raises:
        AdmissionError: If the file escapes the workspace/read_roots, does not exist, is not
            valid JSON, or does not itself declare the requested mock_data id.
    """
    relative = _MOCK_DATA_RELATIVE_TEMPLATE.format(mock_data=mock_data)
    resolved = resolve_in_workspace(workspace, relative, label="mock_data")
    ensure_within_read_roots(workspace, resolved, read_roots, label="mock_data")
    if not resolved.is_file():
        fail_admission(f"mock_data '{mock_data}' has no file at {relative}")
    ledger.charge(f"mock_data '{mock_data}'")
    try:
        data = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        fail_admission(f"mock_data '{mock_data}' is unreadable or corrupt: {exc}")
    if not isinstance(data, dict) or data.get("id") != mock_data:
        fail_admission(f"mock_data '{mock_data}' does not match the file's own id")
    return data
