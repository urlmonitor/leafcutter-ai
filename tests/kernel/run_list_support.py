"""
MODULE: tests.kernel.run_list_support
GOAL: Shared fixtures for the run list and run status tests (DK-900e-2, BO-4600f-3): recorded run
    folders, a minimal install, a fake workspace maker and the CLI entry call.
BUSINESS CONTEXT: The run list is read from run-store files only, so the tests write real run
    folders with FileRunStore and ask the installed command surface about them.
ARCHITECTURE: Imported explicitly (no conftest). Step-run records are written in the decided
    layout <run>/<stage>/attempt-<n>/result.json (ADR-084 Amendment 1 section 9.6).
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from kernel.contracts import HumanQuestion
from kernel.contracts.base import new_id
from kernel.contracts.enums import RunStatus
from kernel.persistence.base import RunRecord
from kernel.persistence.run_store import FileRunStore
from kernel.standalone_agent.cli import main

ROOT = Path(__file__).resolve().parents[2]
QUESTION_ID = "question-0000000000000203"  # store id pattern; the AC writes question-td-0203
QUESTION_TEXT = (
    "Test designer asks: should the provider-unavailable case (exit 3) be covered by an offline "
    "stub test or only by a labelled live run?"
)
THREE_RUNS = {
    "gr-build-0301": RunStatus.COMPLETED,
    "gr-plan-0203": RunStatus.WAITING_HUMAN,
    "wf_799e0215-411": RunStatus.RUNNING,
}

FAKE_MAKER = '''import json, sys
from pathlib import Path

here = Path(__file__).resolve().parent
with open(here / "maker_calls.jsonl", "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
spec = json.loads((here / "maker_answer.json").read_text(encoding="utf-8"))
sys.stdout.write(spec["stdout"])
sys.exit(spec["exit_code"])
'''


def make_install(base: Path, *, log_root: Path | None = None) -> tuple[Path, Path]:
    """Return (install_root, log_root): a minimal install with the location query."""
    install = base / "consumer" / ".leafcutter"
    log_root = log_root or base / "durable" / "logs"
    (install / "scripts" / "knowledge").mkdir(parents=True)
    (install / "config").mkdir()
    log_root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "scripts" / "knowledge" / "sink_resolution.py",
                 install / "scripts" / "knowledge" / "sink_resolution.py")
    (install / "config" / "knowledge_sink.json").write_text(
        json.dumps({"operational_log_root": str(log_root)}), encoding="utf-8")
    return install, log_root


def set_maker_answer(scripts_dir: Path, workspaces: list[dict[str, Any]] | None = None, *,
                     status: str = "ok", exit_code: int = 0, stdout: str | None = None) -> None:
    """Install the fake maker in scripts_dir and set what its `list` verb answers."""
    scripts_dir.mkdir(parents=True, exist_ok=True)
    (scripts_dir / "worktree.py").write_text(FAKE_MAKER, encoding="utf-8")
    if stdout is None:
        answer: dict[str, Any] = {"schema_version": 1, "status": status, "verb": "list",
                                  "code": "OK" if status == "ok" else "INTERNAL_ERROR",
                                  "message": "fake maker answer"}
        if status == "ok":
            answer["workspaces"] = workspaces or []
        stdout = json.dumps(answer)
    (scripts_dir / "maker_answer.json").write_text(
        json.dumps({"stdout": stdout, "exit_code": exit_code}), encoding="utf-8")


def maker_calls(scripts_dir: Path) -> list[list[str]]:
    """Return the argument vectors the fake maker was called with."""
    log = scripts_dir / "maker_calls.jsonl"
    if not log.is_file():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def write_run(log_root: Path, run_id: str, status: RunStatus = RunStatus.RUNNING,
              **extra: Any) -> FileRunStore:
    """Write run.json with the real store; extra keys are added to the serialized record."""
    store = FileRunStore(log_root)
    store.create_run(RunRecord(run_id=run_id, root_task_id=new_id("task"), status=status))
    if extra:
        path = store.run_dir(run_id) / "run.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data.update(extra)
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return store


def write_step(log_root: Path, run_id: str, node_id: str, outcome: str,
               node_kind: str = "code") -> None:
    """Write one step-run record as <run>/<stage>/attempt-1/result.json."""
    folder = log_root / "runs" / run_id / node_id / "attempt-1"
    folder.mkdir(parents=True)
    record = {"id": f"nr-{node_id}", "node_id": node_id, "node_kind": node_kind,
              "model_called": node_kind == "model", "context_tokens": 0,
              "state_keys_read": [], "outcome": outcome}
    (folder / "result.json").write_text(json.dumps(record), encoding="utf-8")


def write_question(store: FileRunStore, run_id: str, interaction_id: str = QUESTION_ID) -> None:
    """Save an unanswered question for the person."""
    store.save_interaction(run_id, HumanQuestion(
        id=interaction_id, work_item_id=new_id("work"), question=QUESTION_TEXT,
        free_text_allowed=True, state_revision=0, created_at=datetime.now(UTC)))


def write_three_runs(log_root: Path) -> None:
    """Write gr-build-0301 (completed), gr-plan-0203 (waiting) and wf_799e0215-411 (running)."""
    for run_id, status in THREE_RUNS.items():
        store = write_run(log_root, run_id, status)
        if run_id == "gr-plan-0203":
            write_step(log_root, run_id, "assemble_context", "passed")
            write_step(log_root, run_id, "design_tests", "waiting", "model")
            write_question(store, run_id)


def call(argv: list[str], install: Path, capsys: Any) -> tuple[int, dict[str, Any], str]:
    """Run the installed command surface and return (exit code, JSON object, raw stdout)."""
    capsys.readouterr()
    code = main(argv, install_root=install)
    out = capsys.readouterr().out
    return code, json.loads(out), out


def ok(argv: list[str], install: Path, capsys: Any) -> dict[str, Any]:
    """Run a command that must succeed and return its JSON object."""
    code, answer, out = call(argv, install, capsys)
    assert code == 0, f"{argv} exited {code}: {out}"
    return answer


def states(listing: dict[str, Any]) -> dict[str, str]:
    """Return {run_id: status} of a list answer, refusing duplicate entries."""
    runs = listing["runs"]
    result = {entry["run_id"]: entry["status"] for entry in runs}
    assert len(result) == len(runs), "a run is listed twice"
    return result


def strings(value: Any) -> list[str]:
    """Return every string value nested anywhere in value."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return [text for item in value for text in strings(item)]
    return []


def snapshot(root: Path) -> dict[str, tuple[bytes, int]]:
    """Return {relative file: (bytes, mtime_ns)} of everything under root."""
    return {p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Red-first support for the run list and status. (#DK-900e-2)
# ====================================================================
