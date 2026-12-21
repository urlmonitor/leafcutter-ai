"""Shared support for the TQ-700d-1 / -i / -ii tests of the shared test-run step.

Every test drives the DEPLOYED ``run_tests.py`` of the shared reference layout (TQ-600a) as a
subprocess started by a chosen launcher interpreter, on a throwaway workspace the helpers below
write. Nothing here imports the step.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import _tq700g1_support as S

REPORT_TEST = (
    "import sys\n"
    "from pathlib import Path\n\n\n"
    "def test_reports_interpreter():\n"
    "    Path(__file__).with_name('interp.txt').write_text(sys.executable, encoding='utf-8')\n"
)
TEST_REL = "tests/test_report.py"
REPORT_FILE = "tests/interp.txt"


def other_launcher() -> str:
    """An interpreter other than the test process's own that can run pytest (else the own one)."""
    candidate = Path("/usr/bin/python3")
    if candidate.is_file() and Path(sys.executable).resolve() != candidate.resolve():
        probe = subprocess.run([str(candidate), "-c", "import pytest"], capture_output=True,
                               check=False)
        if probe.returncode == 0:
            return str(candidate)
    return sys.executable


def make_workspace(root: Path, *, tests: dict[str, str] | None = None) -> Path:
    """A throwaway workspace: ``.git`` marker, pytest.ini and the interpreter-reporting test."""
    S.make_project(root, tests if tests is not None else {"test_report.py": REPORT_TEST})
    (root / ".git").mkdir(exist_ok=True)
    return root.resolve()


def make_venv(root: Path) -> Path:
    """Create ``root/.venv`` with the real ``venv`` module; it can import what the test process can."""
    venv = root / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--system-site-packages", "--without-pip",
                    str(venv)], check=True, capture_output=True)
    site_dir = next((venv / "lib").glob("python*/site-packages"))
    inherited = [p for p in sys.path if p.endswith(("site-packages", "dist-packages"))]
    (site_dir / "launcher_site.pth").write_text("\n".join(inherited) + "\n", encoding="utf-8")
    return venv / "bin" / "python"


def write_script(path: Path, body: str) -> Path:
    """Write an executable shell script."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return path


def fake_uv(bin_dir: Path, marker: Path) -> Path:
    """A ``uv`` that records its call and runs ``uv run --project ROOT python ARGS`` as plain python."""
    return write_script(
        bin_dir / "uv", f'echo "$@" >> "{marker}"\nshift 4\nexec "{sys.executable}" "$@"\n')


def configure_interpreter(root: Path, command: str) -> None:
    """Set testing_context.python_command in the workspace's own skills_config.json."""
    import json

    config = root / ".claude" / "skills_config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({"testing_context": {"python_command": command}}),
                      encoding="utf-8")


def run(layout: Path, args: list[str], *, launcher: str | None = None, path_dirs: list[Path] | None = None,
        only_path_dirs: bool = False, cwd: Path | str | None = None,
        timeout: int = 300) -> subprocess.CompletedProcess:
    """Start the deployed step with *launcher*; PATH is prefixed (or replaced) by *path_dirs*."""
    env = dict(os.environ)
    dirs = [str(d) for d in (path_dirs or [])]
    if only_path_dirs:
        env["PATH"] = os.pathsep.join(dirs)
    elif dirs:
        env["PATH"] = os.pathsep.join([*dirs, env.get("PATH", "")])
    env.pop("VIRTUAL_ENV", None)
    return subprocess.run([launcher or sys.executable, str(S.step_script(layout)), *args],
                          capture_output=True, text=True, timeout=timeout, env=env,
                          cwd=str(cwd) if cwd else None, check=False)


def version_of(interpreter: str) -> str:
    """The version an interpreter reports about itself."""
    out = subprocess.run([interpreter, "-c", "import platform;print(platform.python_version())"],
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


def reported(root: Path) -> str | None:
    """The interpreter path the fixture test wrote, or None when it never ran."""
    target = root / REPORT_FILE
    return target.read_text(encoding="utf-8") if target.is_file() else None


def step_args(root: Path) -> list[str]:
    return S.path_request(root, TEST_REL)


def passed_ids(answer: dict) -> list[str]:
    """Node ids of the tests the answer reports as passed."""
    return [t["nodeid"] for t in answer["tests"] if t["outcome"] == "passed"]
