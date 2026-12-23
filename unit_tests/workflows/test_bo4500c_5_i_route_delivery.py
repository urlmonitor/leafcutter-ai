"""
MODULE: unit_tests/workflows/test_bo4500c_5_i_route_delivery.py
GOAL: BO-4500c-5-i at route level -- the REAL plan-feature.js, driven to its final-gate approval by the ACD-300c
    design-stage harness, reports the delivery the shared review step answered: pr_url, pr_number,
    delivery_status and the delivery-warning text in the route's own final result.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_driven_dev" / "test_design_stage"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _approval_step_support import (  # noqa: E402
    BATCH, calls, prepass_for, resume, route_approval_step, run, step_replies, table,
)
import _bo4500c5i_support as B  # noqa: E402

LABEL = "deliver-authoring-branch"


def _approved_route_result(tmp_path, monkeypatch, reply):
    """The route's final result for an approved batch whose delivery dispatch is answered with `reply`."""
    route_approval_step(monkeypatch)
    dry, applied = step_replies(tmp_path)
    labels = table(prepass_for(tmp_path, BATCH), BATCH, dry, applied, **{LABEL: reply})
    result = run(labels, resume("approve", "high"))
    assert len(calls(result, LABEL)) == 1, [c.label for c in result.agent_calls]
    assert isinstance(result.result, dict), result.result
    return result.result


def test_route_reports_an_opened_review_with_its_number_url_and_delivery_status(tmp_path, monkeypatch):
    # covers: BO-4500c-5-i
    # angle: reachability
    """An opened answer (61) ends the route with that pr_url, pr_number "61", delivery_status ok, no warning."""
    final = _approved_route_result(tmp_path, monkeypatch, B.envelope(B.OPENED))
    assert final["delivery_status"] == "ok", final
    assert final["pr_url"] == B.OPENED["pr_url"], final
    assert str(final["pr_number"]) == "61", final
    assert "Delivery warning" not in final["message"], final["message"]
    assert B.OPENED["pr_url"] in final["message"], final["message"]


@pytest.mark.parametrize("envelope_status", ["ok", "blocker"])
def test_route_reports_a_refused_review_as_a_delivery_warning_with_no_url(tmp_path, monkeypatch, envelope_status):
    # covers: BO-4500c-5-i
    # angle: reachability
    """A refused answer ends the route with no pr_url / pr_number, delivery_status error and the warning text."""
    final = _approved_route_result(tmp_path, monkeypatch, B.envelope(B.REFUSED, status=envelope_status))
    assert final["delivery_status"] == "error", final
    assert not final["pr_url"] and not final["pr_number"], final
    message = final["message"]
    assert "Delivery warning: not delivered: status refused" in message, message
    assert B.REFUSED["reason_code"] in message and B.REFUSED["reason"] in message, message
    assert "Pull request opened" not in message, message
