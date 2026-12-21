"""
MODULE: unit_tests/workflows/_acd_1300e3_support.py
GOAL: Shared runs, scripted replies and command readers for the ACD-1300e-3 tests (the six pause-record steps
    of /plan-feature run as one plain command by the shell-runner executor). Not collected: no tests here.
ARCHITECTURE: Drives the REAL templates/workflows-js/plan-feature.js through run_workflow_under_e2 (the E2 harness),
    built on _acd_300a_support.py. Pause-record steps are scripted in the shell-runner reply shape
    {command, exit_status, stdout, stderr} (pause_store.py's JSON is the stdout STRING). Real-artifact tests take the
    command the run dispatched and run it for real through bash against a temporary workspace that holds a verbatim
    copy of scripts/pause_store.py under .leafcutter/scripts (the layout a maker workspace has).

CONTRACT PINNED HERE (the coder makes these hold):
    - every pause-record dispatch (labels in BASE_LABELS, plus their "-retry-N" re-attempts) has agentType shell-runner;
    - its prompt carries ONE line naming pause_store.py: python "<ws>/.leafcutter/scripts/pause_store.py"
      --store-dir "<ws>/.leafcutter/paused_runs" <subcommand> ..., where <ws> is the accepted workspace_path;
    - the write carries the record as ONE percent-encoded argument, pause_store.py flag `--record-encoded`.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "unit_tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _acd_300a_support import RUN_ID, calls, fresh_table, names, run, terminal, triage  # noqa: E402,F401
from _workflow_engine_harness import workspace_ensure_reply  # noqa: E402

PLAN_FEATURE_JS = REPO_ROOT / "templates" / "workflows-js" / "plan-feature.js"
PAUSE_STORE_SRC = REPO_ROOT / "scripts" / "pause_store.py"
BASE_LABELS = (
    "pause-persist", "pause-persist-verify", "peek-pause-record", "read-pause-record",
    "clear-pause-record", "clear-pause-record-verify", "orphan-scan-pause-record",
)
EXECUTOR = "shell-runner"
WRONG_EXECUTORS = ("worktree-agent", "status-checker", "command-step-runner")
GATE = "gate-ba"
ORPHAN_STATUS = "?? docs/acceptance-criteria/x/ACD-9401.yaml\n"


# ---------------------------------------------------------------- scripted replies
def shell(stdout, exit_status: int = 0, stderr: str = "") -> dict:
    """A shell-runner reply; a dict/list stdout is serialised to the JSON text the real executor relays."""
    text = stdout if isinstance(stdout, str) else json.dumps(stdout)
    return {"command": "(scripted)", "exit_status": exit_status, "stdout": text, "stderr": stderr}


def declined(reason: str = "I did not run this; reading the pause record is not one of my actions", agent: str = EXECUTOR) -> dict:
    return {"declined": True, "agent": agent, "reason": reason}


def present(record: dict | None = None) -> dict:
    return shell({"exists": True, "stale": False, "record": record or {"run_id": RUN_ID, "gate_id": GATE}})


ABSENT = shell({"exists": False, "stale": False, "record": None})


def pause_record(gate: str = GATE, acs=("ACD-9401", "ACD-9402")) -> dict:
    return {
        "run_id": RUN_ID, "gate_id": gate, "status": "paused_awaiting_input",
        "question": {"type": "single_choice", "gate_id": gate, "options": ["approve", "edit", "cancel"]},
        "context": {"stage": "ba", "acs": list(acs), "route": "behavioral"},
    }


def pause_table(**over) -> dict:
    """Labels a fresh, headless run needs to pause at gate-ba with every pause-record step answering as shell-runner."""
    table = fresh_table(triage("behavioral"), **{
        "pause-persist": shell({"ok": True}), "pause-persist-verify": present(),
        "peek-pause-record": ABSENT, "read-pause-record": ABSENT,
        "clear-pause-record": shell({"ok": True}), "clear-pause-record-verify": ABSENT,
    })
    table.update(over)
    return table


def resume_table(record: dict | None = None, **over) -> dict:
    rec = present(record or pause_record())
    return pause_table(**{
        "peek-pause-record": rec, "read-pause-record": rec,
        "branch-check": {"output": "ac-authoring/acd-1300e-3", "exit_code": 0}, **over,
    })


def approve(gate: str = GATE) -> dict:
    return {"resume_answer": {"gate_id": gate, "type": "single_choice", "action": "approve", "channel": "person"}}


# ---------------------------------------------------------------- workspace + runs
class Workspace:
    """A temporary maker-style workspace holding the installed pause_store.py and (optionally) drafted AC files."""

    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="acd1300e3-")
        self.path = Path(self._tmp.name).resolve()
        self.posix = self.path.as_posix()
        scripts = self.path / ".leafcutter" / "scripts"
        scripts.mkdir(parents=True)
        shutil.copyfile(PAUSE_STORE_SRC, scripts / "pause_store.py")
        self.store = self.path / ".leafcutter" / "paused_runs"
        self.script_posix = (scripts / "pause_store.py").as_posix()
        self.store_posix = self.store.as_posix()

    def cleanup(self) -> None:
        self._tmp.cleanup()

    def record_file(self, run_id: str = RUN_ID) -> Path:
        return self.store / f"{run_id}.json"

    def args(self, **extra) -> dict:
        return {"workspace": workspace_ensure_reply(self.posix), **extra}


def go(ws: Workspace, table: dict, args: dict | None = None, user_input: str = "build the widget export"):
    return run(table, ws.args(**(args or {})), user_input)


def is_store_label(label) -> bool:
    return re.sub(r"-retry-\d+$", "", str(label)) in BASE_LABELS


def store_calls(result) -> list:
    return [c for c in result.agent_calls if is_store_label(c.label)]


def base_of(call) -> str:
    return re.sub(r"-retry-\d+$", "", str(call.label))


def of(result, base: str) -> list:
    return [c for c in store_calls(result) if base_of(c) == base]


def command_lines(call) -> list[str]:
    return [ln.strip() for ln in str(call.prompt).splitlines() if "pause_store.py" in ln]


def command_of(call) -> str:
    lines = command_lines(call)
    assert len(lines) == 1, f"{call.label}: expected one command line naming pause_store.py, got {lines!r}"
    return lines[0]


_FORBIDDEN = [
    (r"(^|[\s\"'])cd\s", "cd"), (r"&&", "&&"), (r"\|\|", "||"), (r";", ";"), (r"\|", "pipe"),
    (r"\$\(", "$("), (r"`", "backtick"), (r"^[A-Za-z_][A-Za-z0-9_]*=", "VAR= prefix"), (r"\n", "line break"),
]


def plain_violations(cmd: str, ws: Workspace) -> list[str]:
    """Everything that makes `cmd` not one plain command with absolute double-quoted locations."""
    found = [name for pat, name in _FORBIDDEN if re.search(pat, cmd)]
    shape = rf'^python[0-9.]* "{re.escape(ws.script_posix)}" --store-dir "{re.escape(ws.store_posix)}" [a-z]+ '
    if not re.match(shape, cmd + " "):
        found.append("not python \"<ws>/.leafcutter/scripts/pause_store.py\" --store-dir \"<ws>/.leafcutter/paused_runs\" <sub>")
    return found


def encoded_arg(cmd: str) -> str:
    """The value of the record argument (the token after --record-encoded) in a write command."""
    match = re.search(r"--record-encoded[ =](\S+)", cmd)
    assert match, f"no --record-encoded argument in: {cmd[:300]}"
    return match.group(1)


def encode_record(record: dict) -> str:
    """The percent-encoding the contract names: encodeURIComponent plus ! ' ( ) * ~."""
    return quote(json.dumps(record), safe="").replace("~", "%7E")


# ---------------------------------------------------------------- real execution
def run_for_real(cmd: str, cwd: Path | None = None, codepage: str | None = None) -> subprocess.CompletedProcess:
    bash = shutil.which("bash")
    assert bash, "bash is required to run the dispatched command for real"
    import os
    env = dict(os.environ)
    if codepage:
        env["PYTHONIOENCODING"] = codepage
    return subprocess.run([bash, "-c", cmd], capture_output=True, cwd=str(cwd) if cwd else None, env=env, timeout=20)


def as_reply(proc: subprocess.CompletedProcess) -> dict:
    return shell(proc.stdout.decode("utf-8", "replace"), proc.returncode, proc.stderr.decode("utf-8", "replace"))


def strings_in(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from strings_in(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings_in(v)


def after_answer(result) -> list:
    """The dispatches made after the pause record was read for the answer."""
    idx = max(i for i, c in enumerate(result.agent_calls) if base_of(c) in ("peek-pause-record", "read-pause-record") if is_store_label(c.label))
    return result.agent_calls[idx + 1:]


AUTHORING = re.compile(r"stage-.+-author|commit-.*|approval.*|priority.*|design-prepass")


# A resume whose leftover-draft scan lists one candidate: the run's own draft (ACD-9401 is in pause_record()'s acs),
# so the scan reads the pause record (label orphan-scan-pause-record) and filters it out.
ORPHANS = {
    "scan-orphans-git-status": {"output": ORPHAN_STATUS, "exit_code": 0},
    "scan-orphans-read-file": {"content": "id: ACD-9401\norigin_agent: business-analyst\nreadiness: draft\n"},
    "orphan-scan-pause-record": present(pause_record()),
}
