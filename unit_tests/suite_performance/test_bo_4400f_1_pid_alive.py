"""
MODULE: test_bo_4400f_1_pid_alive
GOAL: scratch.py tells a living owner process from an ended one, on Windows too,
    without sending it a signal (BO-4400f-1).
PROOF SHAPE: a probe process loads templates/scripts/scratch.py and asks it about
    real child processes. The probe has a console of its own: on Windows
    ``os.kill(pid, 0)`` means CTRL_C_EVENT and could otherwise interrupt the
    test runner itself. It runs once with a console and once without, because a
    scheduled or detached run has none.
"""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from ._bo4400f2_cleanup_helpers import REPO_ROOT, sandbox

PROBE = r'''
import importlib.util, json, os, signal, socket, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

base = Path(os.environ["SANDBOX"])
spec = importlib.util.spec_from_file_location("scratch_under_test", sys.argv[1])
scratch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scratch)

# The probe outlives a console-wide Ctrl+C so that it can report it.
own_signals = []
signal.signal(signal.SIGINT, lambda *_: own_signals.append("SIGINT"))

CHILD = """
import signal, sys, time
from pathlib import Path
def note(*_):
    Path(sys.argv[1]).write_text("signalled")
signal.signal(signal.SIGINT, note)
if hasattr(signal, "SIGBREAK"):
    signal.signal(signal.SIGBREAK, note)
Path(sys.argv[2]).touch()
end = time.monotonic() + 60
while time.monotonic() < end:
    time.sleep(0.05)
"""

def ended(code):
    # The Popen handle stays open, so Windows can still open the ended process.
    child = subprocess.Popen([sys.executable, "-c", f"import os; os._exit({code})"])
    child.wait()
    return child

def classify(pid):
    item = base / f"item-{pid}"
    item.mkdir()
    (item / "label.json").write_text(json.dumps({
        "owner_run_id": "x", "route": "pytest", "pid": pid, "host": socket.gethostname(),
        "created_at": "2020-01-01T00:00:00+00:00"}))
    return scratch.classify(str(item), datetime.now(timezone.utc), 24)["reason"]

def start(name, flags):
    """Start a living child; no new process group, which would ignore Ctrl+C."""
    ready = base / f"ready-{name}"
    options = {"creationflags": flags} if os.name == "nt" else {}
    child = subprocess.Popen(
        [sys.executable, "-c", CHILD, str(base / f"signalled-{name}"), str(ready)], **options)
    children.append(child)
    while not ready.exists():
        time.sleep(0.05)
    return child

children = []
report = {}
try:
    same = start("same", 0)
    # A run started from another terminal or by a scheduled task.
    other = start("other", getattr(subprocess, "CREATE_NO_WINDOW", 0))
    report["same_console"] = scratch._pid_alive(same.pid)
    report["other_console"] = scratch._pid_alive(other.pid)
    report["living_classified"] = classify(other.pid)
    time.sleep(1)
    report["children_still_running"] = all(child.poll() is None for child in children)
    report["children_signalled"] = sorted(path.name for path in base.glob("signalled-*"))
finally:
    for child in children:
        child.kill()
        child.wait()
killed, exited, exit_259 = same, ended(0), ended(259 if os.name == "nt" else 3)
report["killed"] = scratch._pid_alive(killed.pid)
report["exited"] = scratch._pid_alive(exited.pid)
report["exit_259"] = scratch._pid_alive(exit_259.pid)
report["ended_classified"] = classify(exited.pid)
report["self"] = scratch._pid_alive(os.getpid())
report["system"] = scratch._pid_alive(4 if os.name == "nt" else 1)
time.sleep(0.5)
report["probe_signalled"] = bool(own_signals)
(base / "report.json").write_text(json.dumps(report))
'''


@pytest.fixture(scope="module", params=["own-console", "no-console"])
def report(request):
    if request.param == "no-console" and sys.platform != "win32":
        pytest.skip("consoles matter on Windows only")
    with sandbox() as box:
        script = box.base / "probe.py"
        script.write_text(PROBE, encoding="utf-8")
        flags = 0
        if sys.platform == "win32":
            flags = {
                "own-console": subprocess.CREATE_NO_WINDOW,
                "no-console": subprocess.DETACHED_PROCESS,
            }[request.param]
        run = subprocess.run(  # noqa: S603
            [sys.executable, str(script), str(REPO_ROOT / "templates" / "scripts" / "scratch.py")],
            cwd=box.base, env=box.env(), capture_output=True, text=True, timeout=60,
            check=False, creationflags=flags,
        )
        result = box.base / "report.json"
        assert result.is_file(), f"probe exit {run.returncode}: {run.stdout}{run.stderr}"
        yield json.loads(result.read_text(encoding="utf-8"))


@pytest.mark.parametrize("which", ["same_console", "other_console", "self", "system"])
def test_running_process_is_alive(report, which):
    # covers: BO-4400f-1
    # angle: criterion
    # must_catch: reading "access denied" (system process) or "not in my
    #   console" as ended
    assert report[which] is True, report


@pytest.mark.parametrize("which", ["killed", "exited", "exit_259"])
def test_ended_process_is_not_alive(report, which):
    # covers: BO-4400f-1
    # angle: boundary
    # must_catch: "the process can be opened" or "exit code is STILL_ACTIVE
    #   (259)" taken as proof of life
    assert report[which] is False, report


def test_probe_sends_no_signal(report):
    # covers: BO-4400f-1
    # angle: discrimination
    # must_catch: os.kill(pid, 0), which is Ctrl+C on Windows
    assert report["children_still_running"], report
    assert report["children_signalled"] == [], report
    assert not report["probe_signalled"], report


def test_owner_state_reaches_the_expiry_decision(report):
    # covers: BO-4400f-1
    # angle: seam
    # must_catch: a living run's old item classified as expired
    assert report["living_classified"] == "owner_active", report
    assert report["ended_classified"] == "owner_ended_and_old", report
