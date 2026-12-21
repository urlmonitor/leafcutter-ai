"""
MODULE: unit_tests/ac_store/test_tkt_600b_1_iii.py
AC: TKT-600b-1-iii -- an epic member generated from an AC that names no risk surface (or no change
    target) still records its own pull-request phase as excluded.
Behavioural: generate_ticket_from_ac.py runs as a real subprocess against a temp AC store with the
--location-kind goal_to_epic passes (epic_tickets._call_generate_ticket_from_ac), and the written
ticket's frontmatter is parsed. Red baseline: _build_agents_map returned the legacy map, which never
consults the phase-deferral declaration, whenever the AC lacked change_target or risk_surface, so
every member of DIAGraph's 39-ticket EPIC-NeverLoseYourPlaceEveryPageShowsWhereIt (2026-12-01, no
source AC carried a risk surface) said `pull-request: needed` and could never be closed.

DECISION HISTORY
====================================================================
- 2026-12-09 [test-writer/TKT-600b-1-iii]: Created the red baseline. (#TICKETLESS reason=quick-fix-ac-first)
====================================================================
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from unit_tests.ac_store.test_generator_frontmatter_gaps import _ac, _parse_frontmatter, _write_ac

_REPO = Path(__file__).resolve().parents[2]
_GEN = _REPO / "scripts" / "ac_store" / "generate_ticket_from_ac.py"
if str(_GEN.parent) not in sys.path:
    sys.path.insert(0, str(_GEN.parent))

import _gtfa_agents_map  # noqa: E402

_NO_RISK = {"risk_surface": None}
_NO_RISK_NO_TARGET = {"risk_surface": None, "change_target": None}


def generate(tmp_path: Path, ac_id: str, location_kind: str, **overrides: object) -> dict:
    """Write one fixture AC, generate its ticket for *location_kind*, and return the ticket frontmatter."""
    ac_dir, tickets = tmp_path / "ac_store", tmp_path / "tickets"
    ac_dir.mkdir()
    tickets.mkdir()
    data = {k: v for k, v in {**_ac(ac_id), **overrides}.items() if v is not None}
    _write_ac(ac_dir, ac_id, data)
    proc = subprocess.run(
        [sys.executable, str(_GEN), "--ac", ac_id, "--ac-root", str(ac_dir), "--tickets-root", str(tickets),
         "--location-kind", location_kind],
        capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, f"rc={proc.returncode}\nstdout={proc.stdout}\nstderr={proc.stderr}"
    (ticket,) = tickets.glob(f"TICKET-*-{ac_id}.md")
    return _parse_frontmatter(ticket)


@pytest.mark.parametrize("missing", [_NO_RISK, _NO_RISK_NO_TARGET], ids=["no-risk-surface", "no-axes"])
def test_epic_member_from_an_ac_without_axes_records_pull_request_excluded(tmp_path, missing):
    # covers: TKT-600b-1-iii
    # angle: criterion
    # must_catch: the legacy agents map ignores the declared epic_member location
    fm = generate(tmp_path, "ZZPR-100a-1", "epic_member", **missing)
    assert fm["agents"].get("pull-request") == "not_needed", fm["agents"]


def test_standalone_ticket_from_an_ac_without_axes_still_needs_its_own_pull_request(tmp_path):
    # covers: TKT-600b-1-iii
    # angle: boundary
    # must_catch: deferring pull-request for every legacy ticket regardless of location
    fm = generate(tmp_path, "ZZPR-100a-2", "standalone", **_NO_RISK_NO_TARGET)
    assert fm["agents"].get("pull-request") == "needed", fm["agents"]


def test_a_legacy_call_that_declares_no_location_is_not_made_to_refuse(tmp_path):
    # covers: TKT-600b-1-iii
    # angle: seam
    # must_catch: the legacy path resolving the declaration on a bare path and refusing location-less callers
    declaration = tmp_path / "phase_deferral.yaml"
    declaration.write_text("epic_member:\n  - pull-request\nstandalone: []\n", encoding="utf-8")
    agents = _gtfa_agents_map._build_agents_map("python-coder", phase_deferral_path=declaration)
    assert agents.get("pull-request") == "needed", agents
