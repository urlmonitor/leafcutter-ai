"""
MODULE: unit_tests/workflows/_pause_real_calls.py
GOAL: Shared readers of the captured calls of a real-executed plan-feature.js run (not collected: no tests here).
BUSINESS CONTEXT: The pause-store workflow tests (ACD-2100a-4, ACD-2100c-3-i) real-execute the pause_store.py command
    of every pause step and need the same view of what ran; moved verbatim out of those files (file-size ratchet).
ARCHITECTURE: Pure functions over the harness payload {calls: [{real_result: {output, ...}}]}.
"""

from __future__ import annotations

import json


def _real_calls(payload: dict) -> list:
    """All captured calls whose prompt was real-executed (a pause_store.py
    dispatch), regardless of label.
    """
    return [c for c in payload.get("calls", []) if c.get("real_result") is not None]


def _parsed_real_result(call: dict):
    rr = call.get("real_result") or {}
    try:
        return json.loads((rr.get("output") or "").strip())
    except (ValueError, TypeError):
        return None


def _write_shaped_calls(payload: dict) -> list:
    """Real-executed calls whose stdout parsed to write_record()'s own output
    shape ({"ok": ..., "idempotent": ..., "path": ...} or
    {"ok": False, "error": ...}) -- identified structurally by the presence
    of the "ok" key, not by matching wording in the dispatching prompt, so
    this stays correct even if a future edit rewords the prompt text.
    """
    out = []
    for c in _real_calls(payload):
        parsed = _parsed_real_result(c)
        if isinstance(parsed, dict) and "ok" in parsed:
            out.append((c, parsed))
    return out


def _read_shaped_calls(payload: dict) -> list:
    """Real-executed calls whose stdout parsed to read_record()'s own output
    shape ({"exists": ..., "stale": ..., "record": ...}) -- identified
    structurally by the presence of the "exists" key.
    """
    out = []
    for c in _real_calls(payload):
        parsed = _parsed_real_result(c)
        if isinstance(parsed, dict) and "exists" in parsed:
            out.append((c, parsed))
    return out
