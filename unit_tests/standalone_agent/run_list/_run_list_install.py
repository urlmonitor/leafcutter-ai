"""Helpers for the run list tests that use the deployed consumer install."""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys


@contextlib.contextmanager
def restored(path: Path):
    """Put a file of the shared install back (or remove it) when the test ends."""
    original = path.read_bytes() if path.is_file() else None
    try:
        yield path
    finally:
        if original is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(original)


@contextlib.contextmanager
def declared_log_root(deployed: Path, log_root: Path):
    """Declare log_root in the install, restoring the declaration afterwards."""
    log_root.mkdir(parents=True, exist_ok=True)
    with restored(deployed / "config" / "knowledge_sink.json") as declaration:
        data = json.loads(declaration.read_text(encoding="utf-8")) if declaration.is_file() else {}
        data["operational_log_root"] = str(log_root)
        declaration.write_text(json.dumps(data), encoding="utf-8")
        yield log_root


def launch(deployed: Path, args: list[str], cwd: Path, *, python: str = sys.executable,
           extra_env: dict[str, str] | None = None,
           stdin: str | None = None) -> subprocess.CompletedProcess:
    """Run the installed launcher bin/leafcutter as a subprocess."""
    launcher = deployed / "bin" / ("leafcutter.cmd" if os.name == "nt" else "leafcutter")
    assert launcher.is_file(), f"Missing installed launcher {launcher.name}"
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "PATH", "PATHEXT", "HOME",
        "USERPROFILE",
    }}
    env["PATH"] = os.pathsep.join(
        [str(launcher.parent), str(Path(sys.executable).parent), env.get("PATH", "")])
    env["LEAFCUTTER_PYTHON"] = python
    env["PYTHONUTF8"] = "1"
    env.update(extra_env or {})
    return subprocess.run([str(launcher), *args], cwd=cwd, env=env, encoding="utf-8", input=stdin,
                          errors="replace", capture_output=True, timeout=120)
