"""
MODULE: scripts/build_orchestration/_wvg_progress.py
GOAL: The progress lines of the wrong-version gate: which step and which test file it is on, so a
    slow run can be told from a hung one (TQ-500g-1-xxv).
BUSINESS CONTEXT: A finish step once sat silent for 25 minutes. Every line carries, in this order:
    step, wrong version with number and total or ``-``, test file or ``-``, seconds in this step,
    the limit that applies, seconds since a test last finished. Names only: old text, new text and
    diffs never appear. Standard output is never written.
ARCHITECTURE: The only place that holds the line format; gate, sweep and runner call it. Each line
    goes to the error stream, flushed at once, and is appended to the file named by
    ``LEAFCUTTER_GATE_PROGRESS_FILE`` when set. A test run is watched by a thread in the WAITING
    process (:func:`watching`), so a test that blocks its own process still gets heartbeats; the
    file starts and test ends come from ``_wvg_progress_plugin`` through an events file. The test run
    loads a copy of that plugin from a fresh temporary folder, so this folder does not join its
    import path. Outside a :func:`step`, :func:`watching` does nothing. A step whose start and end
    lines the parent process writes is entered with ``announce=False``. Standard library only.
"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import sys
import tempfile
import threading
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

import _wvg_limits as limits

_LOG = logging.getLogger("wrong_version_gate")
PROGRESS_ENV = "LEAFCUTTER_GATE_PROGRESS_FILE"
EVENTS_ENV = "LEAFCUTTER_GATE_PROGRESS_EVENTS"
PLUGIN = "_wvg_progress_plugin"
_QUIET_SECONDS = 57.0  # a heartbeat is due after this silence: below the promised 60, above 55 since a test
_POLL_SECONDS = 0.2
_LOCK = threading.Lock()


@dataclass
class _Step:
    """The step being run."""

    name: str
    version: str
    started: float
    limit: float | None


@dataclass
class _State:
    """The process's current step and the time of its last line."""

    step: _Step | None = None
    last_line: float = 0.0


_STATE = _State()


@dataclass(frozen=True)
class Watched:
    """What one watched test run must be given to load the plugin."""

    folder: str  # holds only the plugin copy and the events file
    events: str


def _emit(event: str, file: str = "-", limit: float | None = None, since: str = "-") -> None:
    """Write one line for the current step to the error stream (flushed) and the progress file."""
    current = _STATE.step
    if current is None:
        return
    shown = current.limit if limit is None else limit
    line = " | ".join((
        f"gate progress: {current.name} {event}",
        f"wrong version {current.version}",
        f"file {file}",
        f"{int(time.monotonic() - current.started)} s in this step",
        "limit -" if shown is None else f"limit {int(shown)} s",
        f"since a test finished {since}",
    ))
    line = " ".join(line.splitlines()) + "\n"
    with _LOCK:
        _STATE.last_line = time.monotonic()
        try:
            sys.stderr.flush()
            buffer = getattr(sys.stderr, "buffer", None)
            if buffer is None:
                sys.stderr.write(line)
            else:
                buffer.write(line.encode("utf-8", "backslashreplace"))
            sys.stderr.flush()
            path = os.environ.get(PROGRESS_ENV)
            if path:
                with open(path, "a", encoding="utf-8", errors="backslashreplace") as fh:
                    fh.write(line)
        except (OSError, ValueError) as exc:
            _LOG.warning("a progress line could not be written: %s", exc)


@contextlib.contextmanager
def step(name: str, version: str = "-", limit: float | None = None, announce: bool = True) -> Iterator[None]:
    """Be in one step; write its start and end lines unless *announce* is false (the parent process does)."""
    outer = _STATE.step
    _STATE.step = _Step(name, version, time.monotonic(), limit)
    limits.note(step=name, wrong_version=None, number=None, of=None, test_file=None)
    if announce:
        _emit("start")
    else:
        _STATE.last_line = time.monotonic()  # the parent's start line: the first heartbeat is not due yet
    try:
        yield
    finally:
        if announce:
            _emit("end")
        _STATE.step = outer


def each_version(versions: Sequence) -> Iterator:
    """Yield each wrong version inside its own step, named and numbered (``2 of 3``)."""
    for number, version in enumerate(versions, start=1):
        with step("wrong version", f"{version.name} ({number} of {len(versions)})"):
            limits.note(wrong_version=version.name, number=number, of=len(versions))
            yield version


class _Watcher(threading.Thread):
    """Reads the plugin's events while a test run is waited for, and writes the lines that are due."""

    def __init__(self, label: str, limit: float, events: str | None) -> None:
        super().__init__(daemon=True)
        self.file, self.limit, self.events = label, limit, events
        self.done = threading.Event()
        self._offset = 0
        self._finished = time.monotonic()
        self._any_finished = False
        self._announced = ""

    def _since(self) -> str:
        if self.events is None:
            return "not known"  # no per-test event from this runner: never invent a value
        if not self._any_finished:
            return "none yet"
        return f"{int(time.monotonic() - self._finished)} s ago"

    def drain(self) -> None:
        """Take in the events written since the last call; announce each file that starts."""
        if self.events is None:
            return
        try:
            with open(self.events, "rb") as fh:
                fh.seek(self._offset)
                chunk = fh.read()
        except OSError as exc:
            _LOG.warning("the progress events could not be read: %s", exc)
            return
        complete = chunk[: chunk.rfind(b"\n") + 1]
        self._offset += len(complete)
        for event in complete.decode("utf-8", "replace").splitlines():
            kind, _sep, name = event.partition("\t")
            if kind == "done":
                self._finished, self._any_finished = time.monotonic(), True
            elif kind == "file" and name != self._announced:
                self.file = self._announced = name
                limits.note(test_file=name)
                _emit("file start", name, self.limit, self._since())

    def run(self) -> None:
        """Poll until the run is over; write a heartbeat when one is due."""
        while not self.done.wait(_POLL_SECONDS):
            self.drain()
            if time.monotonic() - _STATE.last_line >= _QUIET_SECONDS:
                _emit("still running", self.file, self.limit, self._since())


@contextlib.contextmanager
def _watched(label: str, limit: float, events: str | None) -> Iterator[None]:
    """Run a watcher for the duration of the block; take in the last events afterwards."""
    watcher = _Watcher(label, limit, events)
    watcher.start()
    try:
        yield
    finally:
        watcher.done.set()
        watcher.join()
        watcher.drain()


def _plugin_folder() -> Watched | None:
    """A fresh folder holding a copy of the plugin and an empty events file; ``None`` when it cannot be made."""
    folder = None
    try:
        folder = tempfile.mkdtemp(prefix="leafcutter_wvg_")
        shutil.copyfile(Path(__file__).with_name(f"{PLUGIN}.py"), Path(folder, f"{PLUGIN}.py"))
        events = Path(folder, "events.log")
        events.touch()
    except OSError as exc:
        _LOG.warning("no progress events for this run: %s", exc)
        if folder:
            _remove(folder)
        return None
    return Watched(folder, str(events))


def _remove(folder: str) -> None:
    """Remove a plugin folder; one that stays behind is only reported."""
    try:
        shutil.rmtree(folder)
    except OSError as exc:
        _LOG.warning("the progress folder %s could not be removed: %s", folder, exc)


@contextlib.contextmanager
def watching(files: Sequence[str], limit: float) -> Iterator[Watched | None]:
    """Watch one pytest run over *files*; yield what the run needs to load the plugin.

    Yields ``None``, and watches nothing, outside a step or when the plugin folder cannot be made.
    """
    watched = _plugin_folder() if _STATE.step is not None else None
    if watched is None:
        yield None
        return
    if len(files) == 1:
        limits.note(test_file=files[0])
    try:
        with _watched(files[0] if len(files) == 1 else "-", limit, watched.events):
            yield watched
    finally:
        _remove(watched.folder)


@contextlib.contextmanager
def watching_whole_files(files: Sequence[str], limit: float) -> Iterator[None]:
    """Watch a run that reports no per-test event (vitest): name its file, or the list of files."""
    if _STATE.step is None:
        yield
        return
    label = ", ".join(files)
    limits.note(test_file=label)
    _emit("file start", label, limit, "not known")
    with _watched(label, limit, None):
        yield


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder/TQ-500g-1-xxv]: New module. Heartbeats come from a
#   thread of the waiting process; file starts come through an events file, never
#   through pytest's output, which the shared parser reads. (#fast-lane/TQ-500g-1-xxv)
# - 2026-12-24 [python-coder/TQ-500g-1-xxv]: The test run loads a copy of the plugin
#   from its own temporary folder, and a step can leave its start and end lines to
#   the parent process (the writer's write step). (#fast-lane/TQ-500g-1-xxv)
# - 2026-12-25 23:44 [python-coder]: Steps, wrong versions and test files are also recorded for the gate's timed-out answer. (#fast-lane/TQ-500g-1-xxiv)
# ====================================================================
