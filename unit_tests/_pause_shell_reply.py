"""
MODULE: unit_tests/_pause_shell_reply.py
GOAL: Shared scripted replies for the pause-record steps of plan-feature.js (ACD-1300e-3). Not collected: no tests here.
ARCHITECTURE: Since ACD-1300e-3 every pause-record step (pause-persist, pause-persist-verify, peek-pause-record,
    read-pause-record, clear-pause-record, clear-pause-record-verify, orphan-scan-pause-record) is ONE plain command
    sent to shell-runner, whose reply is a result {command, exit_status, stdout, stderr}; the JSON that
    pause_store.py prints is the stdout STRING. A bare {exists: ...} / {ok: ...} object is no longer what the
    executor returns, so tests script these labels through `pause_reply`.
"""

from __future__ import annotations

import json
import re
from urllib.parse import unquote

PAUSE_LABELS = (
    "pause-persist", "pause-persist-verify", "peek-pause-record", "read-pause-record",
    "clear-pause-record", "clear-pause-record-verify", "orphan-scan-pause-record",
)
NO_RECORD = {"exists": False, "stale": False, "record": None}


def pause_reply(payload, exit_status: int = 0, stderr: str = "") -> dict:
    """A shell-runner result whose stdout carries pause_store.py's JSON `payload`."""
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return {"command": "(scripted pause_store.py)", "exit_status": exit_status, "stdout": text, "stderr": stderr}


def absent_reply() -> dict:
    """The reply of a pause_store.py `read` that finds no record for the run."""
    return pause_reply(NO_RECORD)


def shell_labels(table: dict) -> dict:
    """`table` with every pause label's bare object (or sequence of them) wrapped as a shell-runner result."""
    def wrap(value):
        if isinstance(value, dict) and "__sequence__" in value:
            return {**value, "__sequence__": [wrap(v) for v in value["__sequence__"]]}
        if isinstance(value, dict) and ("exit_status" in value or "declined" in value):
            return value
        if isinstance(value, dict):
            return pause_reply(value)
        if isinstance(value, list):
            return [wrap(v) for v in value]
        return value
    return {k: (wrap(v) if re.sub(r"-retry-\d+$", "", k) in PAUSE_LABELS else v) for k, v in table.items()}


def written_record(prompt: str) -> dict:
    """The pause record a `pause-persist` command carried (one percent-encoded --record-encoded argument)."""
    match = re.search(r"--record-encoded[ =](\S+)", prompt)
    assert match, f"pause-persist prompt carries no encoded record: {prompt[:400]}"
    return json.loads(unquote(match.group(1)))


# JS for the tests that drive pauseAtGate through their OWN node driver (no shared harness mock): ACD-1300e-3-iii makes
# pauseAtGate confirm that the read-back carries every field the run sent, so a driver that answers
# `pause-persist-verify` with a bare identity stub (a record with no `status`, or none) wraps that reply in
# `__pauseEcho` and calls `__pauseNote` on every dispatch. A record that has a `status` is a deliberate read-back and
# is returned untouched, as is any reply that is not a successful shell-runner result.
PAUSE_ECHO_JS = r"""
var __pauseLastPersist = null;
function __pauseNote(label, prompt) {
  if (/^pause-persist(-retry-[0-9]+)?$/.test(String(label)) && typeof prompt === 'string') { __pauseLastPersist = prompt; }
}
function __pauseEcho(label, reply) {
  try {
    if (!/^pause-persist-verify(-retry-[0-9]+)?$/.test(String(label)) || __pauseLastPersist === null) { return reply; }
    if (!reply || typeof reply.stdout !== 'string' || reply.exit_status !== 0) { return reply; }
    var parsed = JSON.parse(reply.stdout);
    if (!parsed || parsed.exists !== true) { return reply; }
    if (parsed.record && typeof parsed.record === 'object' && parsed.record.status !== undefined) { return reply; }
    var at = __pauseLastPersist.indexOf('--record-encoded');
    if (at < 0) { return reply; }
    var token = __pauseLastPersist.slice(at + '--record-encoded'.length + 1).split(/[ \r\n]/)[0];
    return Object.assign({}, reply, { stdout: JSON.stringify(Object.assign({}, parsed, { record: JSON.parse(decodeURIComponent(token)) })) });
  } catch (e) { return reply; }
}
"""
