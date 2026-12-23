"""
MODULE: unit_tests/ac_store/test_acs_1800c_4.py
GOAL: Guard ACS-1800c-4 - the outcome names in the AC-record writer reference document are
    exactly the writer's closed set, so the document cannot drift from the shipped code.
BUSINESS CONTEXT: Nothing is copied into the test.  The closed set is read from the real
    ``OUTCOMES`` constant of scripts/ac_store/_ac_record_answer.py and the documented set is
    parsed from the outcome table of the real docs/reference/ac-record-writer.md.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ac_store"))

REFERENCE = REPO_ROOT / "docs" / "reference" / "ac-record-writer.md"
_ROW = re.compile(r"^\|\s*`([a-z_]+)`\s*\|")


def documented_outcomes(text: str) -> set[str]:
    """Return the first-column backticked names of the table under the '## Outcomes' heading."""
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.strip() == "## Outcomes"), None)
    assert start is not None, "the reference has no '## Outcomes' heading"
    names: set[str] = set()
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        match = _ROW.match(line)
        if match:
            names.add(match.group(1))
    return names


def test_outcome_names_in_the_reference_equal_the_writers_closed_set():
    # covers: ACS-1800c-4
    # angle: criterion
    """AC-4: the outcome table of the reference names exactly the outcomes of the writer's closed
    set.  Wrong versions caught: a row removed from the table, a row for a name the writer does
    not have, a name renamed in either place.  The failure names the symmetric difference."""
    from _ac_record_answer import OUTCOMES  # noqa: PLC0415

    documented = documented_outcomes(REFERENCE.read_text(encoding="utf-8"))
    code = set(OUTCOMES)
    assert documented, "no outcome rows parsed from the reference table"
    assert documented == code, (
        f"in the code but not documented: {sorted(code - documented)}; "
        f"documented but not in the code: {sorted(documented - code)}"
    )
