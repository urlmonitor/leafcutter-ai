"""
MODULE: _ac_record_guard
GOAL: Every file operation of the AC-record writer on a record: the per-record
    exclusion lock, the temporary copy, the atomic swap and the stale-copy clean-up,
    so a failed or interrupted change leaves the original record byte for byte.
BUSINESS CONTEXT: A change that fails part-way, or two writers racing on one record,
    must never leave a half-written record or an answer that reports a change another
    run erased (ACS-1800b; KI-BO-003, KI-ACS-017).
ARCHITECTURE: Four narrow file-operation functions (``read_record_bytes``,
    ``create_temp_copy``, ``write_all``, ``replace_record``) are the test interface:
    callers reach them through this module's attributes at call time, so a harness
    that assigns an attribute replaces the real operation in process. ``STAGE_HOOK``
    (pause points) and ``CANDIDATE_HOOK`` (candidate tampering) default to None and
    are never reachable from a request, option or environment variable. The lock is an
    operating-system advisory lock on a file in a per-user cache directory (XDG cache or
    ~/.cache on POSIX, LOCALAPPDATA on Windows; no temp-dir setting moves it), named from a hash of the record's resolved path; the OS drops
    it when the holder dies and the writer never deletes lock files. Temporary copies
    are dot-prefixed, carry the record's file name, and never end in .yaml.

DECISION HISTORY:
  - 2026-12-22 [python-coder/ACS-1800b]: Created with ACS-1800b-1..4. The lock
    directory lives outside the store so the store directory only ever holds the
    temporary copy. (#TICKETLESS reason=acs-1800b-ac-driven-no-ticket-file)
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import logging
import os
import stat
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from _ac_record_text import Refusal

if sys.platform == "win32":  # Windows: the platform byte-range lock is used instead
    import msvcrt
else:
    import fcntl

logger = logging.getLogger(__name__)

STAGE_AFTER_READ = "after_read"
STAGE_BEFORE_SWAP = "before_swap"
STAGE_AFTER_SWAP = "after_swap"

STAGE_HOOK: Callable[[str, Path], None] | None = None
CANDIDATE_HOOK: Callable[[bytes], bytes] | None = None

_POLL_SECONDS = 0.02
# Every environment variable this module reads, directly or through Path.home() (ACS-1800d-4).
ENV_VARS_READ = ("HOME", "LOCALAPPDATA", "XDG_CACHE_HOME")


def at_stage(stage: str, record_path: Path) -> None:
    """Call the stage hook, when one is installed, for the named pause point."""
    hook = STAGE_HOOK
    if hook is not None:
        hook(stage, record_path)


def read_record_bytes(path: Path) -> bytes:
    """Return the bytes of the record file at *path*."""
    return path.read_bytes()


def create_temp_copy(record_path: Path) -> tuple[int, Path]:
    """Create the dot-prefixed temporary copy beside *record_path*; return (descriptor, path)."""
    fd, name = tempfile.mkstemp(prefix=f".{record_path.name}.", suffix=".tmp", dir=str(record_path.parent))
    return fd, Path(name)


def write_all(fd: int, data: bytes) -> None:
    """Write every byte of *data* to *fd*, then fsync."""
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]
    os.fsync(fd)


def replace_record(temp_path: Path, record_path: Path) -> None:
    """Swap *temp_path* over *record_path* with one rename."""
    os.replace(temp_path, record_path)


def write_failure(exc: OSError) -> Refusal:
    """Build the failed_write answer naming the operating system's cause."""
    name = errno.errorcode.get(exc.errno or 0, "unknown")
    return Refusal("failed_write", f"the record could not be written: {exc.strerror or exc} ({name})")


def _discard(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("ac_record: cannot remove the temporary copy %s: %s", path, exc)


def remove_stale_copies(record_path: Path) -> None:
    """Remove leftover temporary copies of *record_path* only (call while holding its lock)."""
    prefix = f".{record_path.name}."
    for entry in record_path.parent.iterdir():
        if entry.name.startswith(prefix) and entry.name.endswith(".tmp") and entry.is_file():
            _discard(entry)


def swap_in(record_path: Path, original: bytes, candidate: bytes) -> None:
    """Replace the record with *candidate* if it still equals *original*; no debris on any failure."""
    temp: Path | None = None
    fd: int | None = None
    try:
        fd, temp = create_temp_copy(record_path)
        write_all(fd, candidate)
        written, fd = fd, None
        os.close(written)
        os.chmod(temp, stat.S_IMODE(record_path.stat().st_mode))
        if read_record_bytes(record_path) != original:
            raise Refusal("refused_changed_after_read", "the record changed after it was read; nothing was written")
        at_stage(STAGE_BEFORE_SWAP, record_path)
        replace_record(temp, record_path)
        temp = None
    except OSError as exc:
        logger.warning("ac_record: writing %s failed: %s", record_path, exc)
        raise write_failure(exc) from exc
    finally:
        if fd is not None:
            os.close(fd)
        if temp is not None:
            _discard(temp)


def _lock_dir() -> Path:
    """Per-user lock directory; no temporary-directory setting can move it (ACS-1800b-3)."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "leafcutter" / "ac-record-locks"
    cache = os.environ.get("XDG_CACHE_HOME")
    base = cache if cache and os.path.isabs(cache) else str(Path.home() / ".cache")
    return Path(base) / "leafcutter" / "ac-record-locks"


def _lock_file(record_path: Path) -> Path:
    digest = hashlib.sha256(str(record_path.resolve()).encode("utf-8")).hexdigest()
    return _lock_dir() / f"{digest}.lock"


def _try_lock(fd: int) -> bool:
    if sys.platform == "win32":
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


@contextlib.contextmanager
def record_lock(record_path: Path, wait_seconds: float) -> Iterator[None]:
    """Hold the exclusive per-record lock; Refusal(refused_busy) when not obtained in *wait_seconds*."""
    lock = _lock_file(record_path)
    lock.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        deadline = time.monotonic() + wait_seconds
        while not _try_lock(fd):
            if time.monotonic() >= deadline:
                raise Refusal("refused_busy", f"the record could not be obtained within {wait_seconds:g} seconds")
            time.sleep(_POLL_SECONDS)
        yield
    finally:
        os.close(fd)
