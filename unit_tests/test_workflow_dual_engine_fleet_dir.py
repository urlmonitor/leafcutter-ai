"""
AC-3 fleet-coverage precondition for the dual-engine guard: the workflow scripts directory exists and is non-empty.

Split out of test_workflow_dual_engine.py (ACD-1300e-3) so that file stays within its size
ratchet; the test is moved unchanged.
"""

from __future__ import annotations

from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_WORKFLOWS_DIR = _REPO_ROOT / "templates" / "workflows-js"


def test_workflows_dir_exists() -> None:
    """templates/workflows-js/ directory must exist and contain *.js files.

    Satisfies AC-3: guard covers the whole fleet — if the directory is absent
    or empty the entire suite would vacuously pass, hiding the problem.
    """
    assert _WORKFLOWS_DIR.exists(), (
        f"Workflow scripts directory not found: {_WORKFLOWS_DIR}\n"
        "The dual-engine guard requires templates/workflows-js/ to exist."
    )
    scripts = list(_WORKFLOWS_DIR.glob("*.js"))
    assert len(scripts) > 0, (
        f"No *.js files found in {_WORKFLOWS_DIR}.\n"
        "The dual-engine guard requires at least one workflow script."
    )
