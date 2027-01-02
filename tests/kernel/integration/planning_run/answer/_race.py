"""A cancel and a continue of one run at a fixed moment (DK-900f-2-iii). Not a test module.

    python -I _race.py <code root> <install root> <gate folder> <label> <mode> <args...>

mode: cancel <run id> <proof> <config dir>     the real `cancel` command (kernel.graphs.cli)
      continue <run id> <calls file>           continue_planning_run, scripted stand-ins
      report <run id> <event json> <calls>     resume_build_run, build-run stand-ins

The child holds at its first FileRunStore.compare_and_update of the status in question
(cancelled for the cancel, running for the other two): it writes <label>.read, waits for
<label>.write, calls the real method, writes <label>.wrote and waits for <label>.go. The parent
releases these in a fixed order, so no order depends on timing. Label "-" holds nowhere.

This module imports the standard library only at the top: the child runs it before the code
root is on its path. The parent's helpers import the kernel where they need it.
"""

import importlib.util
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve()
ROOT = HERE.parents[5]
_WAIT_SECONDS = 240


def _wait_for(path: Path, alive=None) -> None:
    deadline = time.monotonic() + _WAIT_SECONDS
    while not path.exists():
        if alive is not None and alive.poll() is not None and not path.exists():
            raise AssertionError(f"the process ended before {path.name}: {alive.said()}")
        assert time.monotonic() < deadline, f"{path.name} never appeared"
        time.sleep(0.02)


class Child:
    """One racing process and the files it is held by."""

    def __init__(self, install: Path, gate_dir: Path, label: str, mode: str, *args: str,
                 code_root: Path = ROOT) -> None:
        gate_dir.mkdir(parents=True, exist_ok=True)
        self.gate_dir, self.label = gate_dir, label
        name = label if label != "-" else mode
        self.out, self.err = gate_dir / f"{name}.out", gate_dir / f"{name}.err"
        line = [sys.executable, "-I", "-B", "-X", "utf8", str(HERE), str(code_root),
                str(install), str(gate_dir), label, mode, *args]
        with open(self.out, "wb") as out, open(self.err, "wb") as err:
            self.process = subprocess.Popen(line, stdout=out, stderr=err, stdin=subprocess.DEVNULL)

    def poll(self):
        return self.process.poll()

    def said(self) -> str:
        return self.err.read_text(encoding="utf-8", errors="replace")[-3000:]

    def reached(self, mark: str) -> None:
        _wait_for(self.gate_dir / f"{self.label}.{mark}", self)

    def release(self, mark: str) -> None:
        (self.gate_dir / f"{self.label}.{mark}").touch()

    def answer(self) -> dict:
        """Wait for the child's end and return what it reported."""
        try:
            self.process.wait(timeout=_WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            self.process.kill()
            raise AssertionError(f"{self.label} did not end: {self.said()}") from None
        lines = self.out.read_text(encoding="utf-8", errors="replace").strip().splitlines()
        assert lines, f"{self.label} said nothing: {self.said()}"
        return {"exit": self.process.returncode, **json.loads(lines[-1])}

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=30)


def race(first: Child, second: Child) -> tuple[dict, dict]:
    """Let both reach their write, take `first`'s write before `second`'s, then let both go.

    `second` is the loser of the write. It is released first and ends before `first` goes on,
    so the winner cannot move the run on while the loser is still being judged.
    """
    try:
        first.reached("read")
        second.reached("read")
        first.release("write")
        first.reached("wrote")
        second.release("write")
        second.reached("wrote")
        second.release("go")
        lost = second.answer()
        first.release("go")
        return first.answer(), lost
    finally:
        first.stop()
        second.stop()


def cancel_proof(config_dir: Path, run_id: str) -> str:
    """The proof a cancel typed at the terminal carries."""
    from kernel.interaction import channel_proof

    key = channel_proof.load_or_create_key(config_dir)
    return channel_proof.compute_proof(key, run_id, "cancel", 0, "terminal", {})


def write_cancel(store, run_id: str) -> None:
    """Record a cancel in the form the cancel command writes (for a run it would refuse)."""
    from kernel.contracts.base import utc_now
    from kernel.contracts.enums import RunStatus
    from kernel.persistence.base import CancelInfo, StatusChange

    record, at = store.get_run(run_id), utc_now()
    cancelled = record.model_copy(update={
        "status": RunStatus.CANCELLED, "updated_at": at,
        "cancel": CancelInfo(by="human:person", at=at, channel="terminal"),
        "last_status_change": StatusChange(
            by="person", channel="terminal", at=at, why="the person cancelled the run")})
    assert store.compare_and_update(cancelled, record.state_revision)


def before_running_write(monkeypatch, action, *, stored=None, skip: int = 0) -> list[str]:
    """Run `action(store, run_id)` just before a write of status running, then delegate.

    `stored` limits it to writes over a record of that status; `skip` lets that many pass.
    Returns a list that holds the run id once the action ran.
    """
    from kernel.persistence.run_store import FileRunStore

    real = FileRunStore.compare_and_update
    seen: list[str] = []
    fired: list[str] = []

    def wrapped(store, record, expected_revision):
        if not fired and record.status.value == "running" and (
                stored is None or store.get_run(record.run_id).status.value == stored):
            seen.append(record.run_id)
            if len(seen) > skip:
                fired.append(record.run_id)
                action(store, record.run_id)
        return real(store, record, expected_revision)

    monkeypatch.setattr(FileRunStore, "compare_and_update", wrapped)
    return fired


def kept(run_dir: Path) -> tuple[str, ...]:
    """Status, cancel and last status change of run.json, as stored."""
    saved = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    return tuple(json.dumps(saved.get(name), sort_keys=True)
                 for name in ("status", "cancel", "last_status_change"))


# -- the child ---------------------------------------------------------

def _hold(gate_dir: Path, label: str, status: str) -> None:
    from kernel.persistence.run_store import FileRunStore

    real = FileRunStore.compare_and_update
    held: list[bool] = []

    def gated(store, record, expected_revision):
        if held or record.status.value != status:
            return real(store, record, expected_revision)
        held.append(True)
        (gate_dir / f"{label}.read").touch()
        _wait_for(gate_dir / f"{label}.write")
        try:
            return real(store, record, expected_revision)
        finally:
            (gate_dir / f"{label}.wrote").touch()
            _wait_for(gate_dir / f"{label}.go")

    setattr(FileRunStore, "compare_and_update", gated)


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _noted(calls_file: str) -> None:
    from kernel.standalone_agent import graph_node

    real = graph_node.run_assignment

    def noted(assignment, **parameters):
        with open(calls_file, "a", encoding="utf-8") as log:
            log.write(json.dumps({"pid": os.getpid(), "assignment": assignment}) + "\n")
        return real(assignment, **parameters)

    graph_node.run_assignment = noted


def _scripted(models) -> None:
    load = models.load_step_settings

    def guarded(*args, **kwargs):
        settings = load(*args, **kwargs)
        assert settings.provider == "scripted", f"a test would call {settings.provider}"
        return settings

    models.load_step_settings = guarded


def _continue(install: Path, run_id: str, calls_file: str):
    from kernel.graphs import plan_feature
    from kernel.graphs.planning import models
    from kernel.standalone_agent.families.planning import family

    answers = _load("planning_answers", HERE.parent.parent / "_answers.py")
    family.STAGES.update(answers.replacements(family))
    _scripted(models)
    _noted(calls_file)
    return lambda: plan_feature.continue_planning_run(run_id, install_root=install)


def _report(install: Path, run_id: str, event: str, calls_file: str):
    from kernel.graphs import build_run
    from kernel.graphs.workspace_steps import models

    integration = HERE.parents[2]
    answers = _load("build_answers", integration / "build_run" / "_answers.py")
    _load("gh_stand_in", integration / "run_feedback" / "_gh_stand_in.py").redirect()
    answers.install(setattr, [], [], tests="red")
    _scripted(models)
    _noted(calls_file)
    return lambda: build_run.resume_build_run(run_id, json.loads(event), install_root=install)


def main(argv: list[str]) -> int:
    code_root, install_root, gate_dir, label, mode, *args = argv
    sys.path.insert(0, code_root)
    install = Path(install_root)
    if label != "-":
        _hold(Path(gate_dir), label, "cancelled" if mode == "cancel" else "running")
    if mode == "cancel":
        from kernel.graphs import cli

        run_id, proof, config_dir = args
        return cli.main(["cancel", run_id, "--channel", "terminal", "--proof", proof],
                        install_root=install, config_dir=Path(config_dir))
    modes: dict[str, Callable[..., Callable[[], Any]]] = {"continue": _continue, "report": _report}
    act = modes[mode](install, *args)
    try:
        outcome = act()
    except Exception as exc:  # the parent judges the type and the text
        print(json.dumps({"ok": False, "type": type(exc).__name__, "text": str(exc)}))
        return 0
    print(json.dumps({"ok": True, "status": outcome.status}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
