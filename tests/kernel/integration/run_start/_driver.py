"""The test-only way to put a route into the run command, as caller and as worker process.

    python -I _driver.py <mode> <code root> <install root> <pid folder> <command arguments...>

mode: command (test routes, this file as the worker), default-worker (test routes, the install's
own worker), bad-worker (a worker program that does not exist), worker (the worker process).

Only a Python program that imports the kernel can pass `routes`; the installed launcher never
does, and no option, variable or file of an install can. That is the whole seam.
"""

from __future__ import annotations

import json
import os
import sys
import time
from functools import partial
from pathlib import Path
from typing import Any

GATE = "release"
GATE_SECONDS = 90
REFUSED_SUBJECT = "UXP-000-0"
CANCELLED_WORDS = "UXP-000-0 is cancelled"
EXPLOSION = "route exploded on purpose"
LAST_WORDS = "last words of a dying worker"


class HeldRequest:
    """The request of a test route: subject ids and the fields of a --request file."""

    def __init__(self, *subject_ids: str, **fields: Any) -> None:
        if REFUSED_SUBJECT in subject_ids:
            raise ValueError(CANCELLED_WORDS)
        self.subject_ids = list(subject_ids)
        self.fields = fields


def _console() -> dict[str, Any]:
    """What this process has of a console (Windows) or a session (POSIX)."""
    if sys.platform != "win32":
        return {"sid": os.getsid(0)}
    import ctypes

    kernel32 = ctypes.windll.kernel32
    kernel32.GetConsoleWindow.restype = ctypes.c_void_p
    pids = (ctypes.c_uint32 * 64)()
    count = kernel32.GetConsoleProcessList(pids, 64)
    window = kernel32.GetConsoleWindow()
    visible = bool(window) and bool(ctypes.windll.user32.IsWindowVisible(ctypes.c_void_p(window)))
    return {"console_cp": kernel32.GetConsoleCP(), "attached": list(pids[:count]),
            "window_visible": visible}


def _held(request: HeldRequest, *, install_root: Path, workspace: Path, run_id: str) -> None:
    """A route with one step that waits until the test releases it."""
    from kernel.contracts.base import utc_now
    from kernel.contracts.enums import RunStatus
    from kernel.graphs import run_control

    store = run_control.open_store(install_root)
    record = store.get_run(run_id)  # a route adopts the record the start wrote
    report = {"pid": os.getpid(), "subject_ids": request.subject_ids, "fields": request.fields,
              "workspace": str(workspace), "status_at_start": record.status.value, **_console()}
    target = Path(workspace) / f"report-{run_id}.json"
    partial = target.with_suffix(".partial")
    partial.write_text(json.dumps(report), encoding="utf-8")
    os.replace(partial, target)
    deadline = time.monotonic() + GATE_SECONDS
    while not (Path(workspace) / GATE).exists():
        if time.monotonic() > deadline:
            raise TimeoutError("the test never released the gate")
        time.sleep(0.05)
    step = store.run_dir(run_id) / "build" / "attempt-1"
    step.mkdir(parents=True)
    (step / "result.json").write_text(json.dumps(
        {"node_id": "build", "node_kind": "code", "outcome": "passed"}), encoding="utf-8")
    record = store.get_run(run_id)
    store.update_run(record.model_copy(
        update={"status": RunStatus.COMPLETED, "updated_at": utc_now()}))


def _raising(request: HeldRequest, **_: Any) -> None:
    raise RuntimeError(EXPLOSION)


def _dying(request: HeldRequest, **_: Any) -> None:
    print(LAST_WORDS, file=sys.stderr, flush=True)
    os._exit(7)


def _not_installed() -> Any:
    raise ImportError("this route's graph is not part of the install")


def _entry(start: Any) -> tuple[Any, Any]:
    return HeldRequest, start


def routes() -> dict[str, Any]:
    """The test registry; two names are those of the real routes."""
    from kernel.graphs.routes import Route

    entries = {"plan-feature": _held, "build-feature": _held, "held-route": _held,
               "raising-route": _raising, "dying-route": _dying}
    made = {name: Route(name=name, load=partial(_entry, start))
            for name, start in entries.items()}
    made["absent-route"] = Route(name="absent-route", load=_not_installed)
    return made


def main(argv: list[str]) -> int:
    mode, code_root, install_root, pid_dir, *args = argv
    sys.path.insert(0, code_root)
    import kernel

    assert Path(kernel.__file__).resolve().is_relative_to(Path(code_root).resolve()), kernel
    if mode == "worker":
        (Path(pid_dir) / f"{os.getpid()}.pid").write_text("", encoding="utf-8")
        from kernel.graphs import worker

        return worker.main(args, install_root=Path(install_root), routes=routes())
    from kernel.graphs import cli

    seam: dict[str, Any] = {"routes": routes()}
    if mode == "command":
        seam["worker_command"] = [sys.executable, "-I", "-B", "-X", "utf8", __file__, "worker",
                                  code_root, install_root, pid_dir]
    elif mode == "bad-worker":
        seam["worker_command"] = [str(Path(pid_dir) / "no-such-program")]
    return cli.main(args, install_root=Path(install_root), **seam)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
