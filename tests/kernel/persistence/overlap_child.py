"""
MODULE: tests.kernel.persistence.overlap_child
GOAL: One of two real processes that change the same run at the same moment, plus the gate that
    makes their meeting point certain, for the parent test and the child alike.
BUSINESS CONTEXT: DK-900f-2-ii (and DK-900f-2-iii after it): the answer command, the cancel
    command and a continuation are separate processes that write one run.json.
ARCHITECTURE: Not a test module. `python -m tests.kernel.persistence.overlap_child <gate>
    <label> <run_id> workspace <log_root> <slug>` or `... cancel <install> <config_dir> <proof>`.
    The child wraps FileRunStore.compare_and_update at class level. On its first matching write
    it has read the record: it writes <label>.read into the gate folder, waits for
    <label>.write, calls the real method, writes <label>.wrote, waits for <label>.go and
    returns. Only files order the processes; the time limits exist so that a hang fails.
"""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from unittest import mock

from kernel.graphs import cli, runtime
from kernel.persistence.base import RunRecord
from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.run_start._support import clean_env

ROOT = Path(__file__).resolve().parents[3]
HANG_SECONDS = 90


def wait_for_file(path: Path, process: subprocess.Popen[str] | None = None) -> None:
    """Return once the file exists; fail if its writer has ended or nothing happens."""
    deadline = time.monotonic() + HANG_SECONDS
    while not path.exists():
        if process is not None and process.poll() is not None and not path.exists():
            _, err = process.communicate()
            raise AssertionError(f"the process ended before {path.name}: {err}")
        if time.monotonic() > deadline:
            raise AssertionError(f"nobody wrote {path.name} within {HANG_SECONDS} s")
        time.sleep(0.02)


def install_gate(gate: Path, label: str, run_id: str,
                 when: Callable[[RunRecord], bool] = lambda record: True) -> None:
    """Hold this process at its first write of the run that `when` accepts."""
    real = FileRunStore.compare_and_update
    fired: list[bool] = []

    def gated(store: FileRunStore, record: RunRecord, expected_revision: int) -> bool:
        if fired or record.run_id != run_id or not when(record):
            return real(store, record, expected_revision)
        fired.append(True)
        (gate / f"{label}.read").touch()
        wait_for_file(gate / f"{label}.write")
        try:
            written = real(store, record, expected_revision)
        finally:
            (gate / f"{label}.wrote").touch()
        wait_for_file(gate / f"{label}.go")
        return written

    # Never stopped: the gate holds for the rest of this child process.
    mock.patch.object(FileRunStore, "compare_and_update", gated).start()


def spawn(gate: Path, label: str, run_id: str, *args: str) -> subprocess.Popen[str]:
    """Start one gated child process."""
    line = [sys.executable, "-B", "-X", "utf8", "-m", "tests.kernel.persistence.overlap_child",
            str(gate), label, run_id, *args]
    return subprocess.Popen(line, cwd=ROOT, env=clean_env(), stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8",
                            errors="replace")


def write_in_order(gate: Path, processes: dict[str, subprocess.Popen[str]],
                   order: Sequence[str]) -> dict[str, tuple[int, str, str]]:
    """Let both read, then write one after the other in `order`, then let both go on.

    Returns:
        dict: {label: (exit code, stdout, stderr)}.
    """
    try:
        for label, process in processes.items():
            wait_for_file(gate / f"{label}.read", process)
        for label in order:
            (gate / f"{label}.write").touch()
            wait_for_file(gate / f"{label}.wrote", processes[label])
        for label in order:
            (gate / f"{label}.go").touch()
        ended = {}
        for label, process in processes.items():
            out, err = process.communicate(timeout=HANG_SECONDS)
            ended[label] = (process.returncode, out, err)
        return ended
    finally:
        for process in processes.values():
            if process.poll() is None:
                process.kill()
                process.communicate()


def maker_answer(slug: str, folder: Path) -> dict[str, str]:
    """An ok answer of the workspace maker for branch ac/<slug>."""
    return {"status": "ok", "kind": "ac", "slug": slug, "branch": f"ac/{slug}",
            "workspace_path": str(folder / slug)}


def main(argv: list[str]) -> int:
    """Make one change to the run through its real writer."""
    gate, label, run_id, mode, *args = argv
    install_gate(Path(gate), label, run_id)
    if mode == "workspace":
        log_root, slug = args
        runtime.record_workspace(
            FileRunStore(Path(log_root)), run_id, maker_answer(slug, Path(log_root)))
        return 0
    install, config_dir, proof = args
    return cli.main(["cancel", run_id, "--channel", "terminal", "--proof", proof],
                    install_root=Path(install), config_dir=Path(config_dir))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Red-first two-process gate. (#DK-900f-2-ii)
# ====================================================================
