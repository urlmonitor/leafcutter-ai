"""
MODULE: unit_tests/ac_store/test_tkt_600a_5.py
AC: TKT-600a-5 -- a generated ticket always records a risk surface, so the ticket frontmatter guard
    accepts it: the source AC's own value, else the documented default, announced on stderr.
Behavioural: generate_ticket_from_ac.py runs as a real subprocess against a temp AC store; the written
ticket is parsed and handed to the real ticket_frontmatter_guard.py the way the PostToolUse hook runs.
Red baseline: the generator emitted risk_surface only when the AC carried one, and the guard requires
it, so every ticket generated from an AC without one was flagged on every edit (DIAGraph, 2026-12-01:
38 of 39 epic members).

DECISION HISTORY
====================================================================
- 2026-12-09 [test-writer/TKT-600a-5]: Created the red baseline. (#TICKETLESS reason=quick-fix-ac-first)
====================================================================
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from unit_tests.ac_store.test_generator_frontmatter_gaps import (
    _ac,
    _make_project_root_marker,
    _parse_frontmatter,
    _run_frontmatter_guard,
    _write_ac,
)

_GEN = Path(__file__).resolve().parents[2] / "scripts" / "ac_store" / "generate_ticket_from_ac.py"
DOCUMENTED_DEFAULT = "internal"
ANNOUNCEMENT = "names no risk_surface"


def generate(tmp_path: Path, ac_id: str, **overrides: object) -> tuple[Path, str]:
    """Generate an epic-member ticket from one fixture AC; return the ticket path and the generator's stderr."""
    ac_dir, tickets = tmp_path / "ac_store", tmp_path / "tickets"
    ac_dir.mkdir()
    tickets.mkdir()
    _make_project_root_marker(tmp_path)
    data = {k: v for k, v in {**_ac(ac_id), **overrides}.items() if v is not None}
    _write_ac(ac_dir, ac_id, data)
    proc = subprocess.run(
        [sys.executable, str(_GEN), "--ac", ac_id, "--ac-root", str(ac_dir), "--tickets-root", str(tickets),
         "--location-kind", "epic_member"],
        capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, f"rc={proc.returncode}\nstdout={proc.stdout}\nstderr={proc.stderr}"
    (ticket,) = tickets.glob(f"TICKET-*-{ac_id}.md")
    return ticket, proc.stderr


def test_ticket_from_an_ac_without_a_risk_surface_records_the_default_and_passes_the_guard(tmp_path):
    # covers: TKT-600a-5
    # angle: criterion
    # must_catch: risk_surface left out of the ticket because the AC did not carry one
    ticket, stderr = generate(tmp_path, "ZZRS-100a-1", risk_surface=None)
    assert _parse_frontmatter(ticket).get("risk_surface") == DOCUMENTED_DEFAULT
    blocked, reason = _run_frontmatter_guard(ticket)
    assert not blocked, reason
    announced = [line for line in stderr.splitlines() if ANNOUNCEMENT in line]
    assert len(announced) == 1 and "ZZRS-100a-1" in announced[0] and DOCUMENTED_DEFAULT in announced[0], stderr


def test_the_acs_own_risk_surface_is_carried_unchanged_and_nothing_is_announced(tmp_path):
    # covers: TKT-600a-5
    # angle: boundary
    # must_catch: the default overwriting a risk surface the AC did state
    ticket, stderr = generate(tmp_path, "ZZRS-100a-2", risk_surface="contract_boundary")
    assert _parse_frontmatter(ticket).get("risk_surface") == "contract_boundary"
    assert ANNOUNCEMENT not in stderr, stderr
