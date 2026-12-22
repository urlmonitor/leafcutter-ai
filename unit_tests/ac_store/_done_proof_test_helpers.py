"""Shared fixture builders for the done-proof test files.

The done-proof tests each wrote the same two builders: a synthetic AC record
written with ``yaml.safe_dump`` (never a hand-typed literal) and a real test
file written with ``textwrap.dedent``. They live here once; each test file
binds the defaults it needs.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import yaml


def write_ac(
    ac_root: Path,
    ac_id: str,
    *,
    status: str = "active",
    work_status: str = "todo",
    level: str = "L2",
    readiness: str = "draft",
    component: str = "build-orchestration",
    title: str = "Synthetic test AC",
    covered_by: list[str] | None = None,
) -> Path:
    """Write a minimal AC YAML using yaml.safe_dump (fixture-authenticity mandate).

    Args:
        ac_root: Root directory of the synthetic AC store.
        ac_id: Identifier for the AC.
        status: AC lifecycle status ("active", "deprecated", ...).
        work_status: AC work status ("todo", "done", ...).
        level: Flight level string.
        readiness: Readiness value written to the record.
        component: Component value written to the record.
        title: Title prefix; the AC id is appended.
        covered_by: Child AC ids; a non-empty list makes the AC a composite.

    Returns:
        Path to the written YAML file.
    """
    subdir = ac_root / "test-component"
    subdir.mkdir(parents=True, exist_ok=True)
    path = subdir / f"{ac_id}.yaml"
    data: dict = {
        "id": ac_id,
        "title": f"{title} {ac_id}",
        "component": component,
        "level": level,
        "status": status,
        "work_status": work_status,
        "readiness": readiness,
        "priority": "medium",
        "depends_on": [],
        "amended_by": [],
        "covered_by": covered_by or [],
        "implemented_by": [],
        "superseded_by": None,
    }
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def write_test_file(test_root: Path, filename: str, content: str) -> Path:
    """Write a real test file (dedented) into *test_root* and return its path."""
    test_root.mkdir(parents=True, exist_ok=True)
    path = test_root / filename
    path.write_text(textwrap.dedent(content), encoding="utf-8")
    return path
