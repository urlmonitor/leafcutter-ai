"""
MODULE: unit_tests/build_orchestration/_tq500g1xxiv_fixtures.py
GOAL: Shared REAL sandbox and drivers for the TQ-500g-1-xxiv tests (one overall time limit of the
    wrong-version gate's finish step, inner limits, and no process left behind).
BUSINESS CONTEXT: Every gate run is the production command line on a real git repo and a real AC
    store (yaml.safe_dump); replies are written with json.dumps. Time is made to pass by real
    sleeps in real test files, or by a sitecustomize.py on PYTHONPATH (the interpreter loads it in
    every child process), never by mocking the gate.
ARCHITECTURE: Not a test file (leading underscore). Builds on the TQ-500g-1-ix / -x / -v fixtures.
"""

from __future__ import annotations

import inspect
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1ix_fixtures as ix
import unit_tests.build_orchestration._tq500g1v_gate_fixtures as g
import unit_tests.build_orchestration._tq500g1x_fixtures as x

COVER = x.E1
W1, W2, W3 = "drop the retry_due condition", "retry only once", "refresh from the settings file"
# Each wrong version leaves its own marker, so a test can tell which one it runs under
# (and none of them equals "the fix undone" byte for byte).
REPLACEMENTS = {
    W1: ("refresh_config.py", x.COND + ":", x.COND_ALT + ":  # wv-one"),
    W2: ("settings.py", "RETRY_LIMIT = 3", "RETRY_LIMIT = 1  # wv-two"),
    W3: ("refresh_config.py", 'return "refresh"', 'return "skip"  # wv-three'),
}
STRONG = ('    assert refresh_config(True, False) == "skip"\n'
          '    assert refresh_config(True, True) == "refresh"\n    assert retry_limit() == 3\n')
WEAK = '    assert refresh_config(True, False) in ("skip", "refresh")\n'
TREE_SOURCE = (
    '    tree = Path(__file__).resolve().parent.parent\n'
    '    source = "".join((tree / n).read_text(encoding="utf-8") for n in ("refresh_config.py", "settings.py"))\n'
)


def covering_file(before: str = "", asserts: str = STRONG) -> str:
    """The covering test file: *before* (indented statements) runs ahead of the assertions."""
    return (x._HEAD + "from refresh_config import refresh_config, retry_limit\n\n\n"  # noqa: SLF001
            + f"def {COVER}():\n    # covers: {ix.AC_ID}\n" + before + asserts)


def build(root: Path, *, versions: tuple[str, ...] = (W1,), covering: str | None = None,
          base_extra: dict | None = None) -> x.XSandbox:
    """Base commit (old gate, covering test, *base_extra* files), then the committed fix."""
    work, _ = gitfx.make_worktree(root, {"README.md": "sandbox\n"})
    files = {".gitignore": "__pycache__/\n.pytest_cache/\n", "refresh_config.py": x.BASE_SRC,
             "settings.py": x.SETTINGS, x.TEST_FILE: covering or covering_file(), **(base_extra or {})}
    for rel, text in files.items():
        write(work / rel, text)
    base_sha = gitfx.commit_all(work, "base")
    write(work / "refresh_config.py", x.FIX_SRC)
    gitfx.commit_all(work, "the fix")
    ac_root = root / "ac_store"
    spec = [{"name": COVER, "must_catch": list(versions), "in_scope_files": list(x.SETTINGS_FILES)}]
    gitfx.write_ac_yaml(ac_root, ix.AC_ID, spec)
    return x.XSandbox(root, work, ac_root, False, base_sha)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def reply(*versions: str) -> str:
    """The test-breaker reply preparing *versions*."""
    return g.reply_text([ix.prep(name, REPLACEMENTS[name]) for name in versions])


def hook_env(folder: Path, source: str) -> dict:
    """Write *source* as sitecustomize.py into *folder* and put it first on PYTHONPATH."""
    write(folder / "sitecustomize.py", source)
    existing = os.environ.get("PYTHONPATH")
    return {"PYTHONPATH": os.pathsep.join([str(folder), *([existing] if existing else [])])}


def run_finish(sb: x.XSandbox, stdin: str, *, limit: int | None = None, env_extra: dict | None = None,
               watchdog: int = 400, **kw):
    """Run the production ``finish`` command; return ``(proc, JSON, wall seconds)``."""
    cmd = g.finish_cmd(sb, **kw)
    if limit is not None:
        cmd += ["--limit-seconds", str(limit)]
    env = dict(x.env(), **(env_extra or {}))
    started = time.monotonic()
    raw = subprocess.run(cmd, cwd=sb.work, input=stdin.encode("utf-8"), capture_output=True,
                         timeout=watchdog, env=env, check=False)
    elapsed = time.monotonic() - started
    proc = subprocess.CompletedProcess(raw.args, raw.returncode, raw.stdout.decode("utf-8", "replace"),
                                       raw.stderr.decode("utf-8", "replace"))
    return proc, ix.parse_one_json(proc, "gate"), elapsed


def alive(pid: int) -> bool:
    """True while *pid* runs (a zombie counts as gone). Self-contained: its source is copied into sandboxes."""
    import os
    import sys

    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        kernel.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
        kernel.CloseHandle(ctypes.c_void_p(handle))
        return code.value == 259
    if sys.platform.startswith("linux"):
        try:
            with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as fh:
                stat = fh.read()
        except OSError:
            return False
        return stat.rsplit(")", 1)[1].split()[0] not in ("Z", "X")
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def probe_module(state: Path) -> None:
    """Write ``alive_probe.py`` (the function above) into *state*, for processes inside a sandbox."""
    write(state / "alive_probe.py", inspect.getsource(alive))


def recorded_pids(path: Path) -> list[int]:
    return [int(line) for line in path.read_text(encoding="utf-8").split()] if path.exists() else []


def stop_recorded(pids: list[int]) -> None:
    """Stop leftovers of THIS test only: the pids its own processes wrote down."""
    for pid in pids:
        if alive(pid):
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError as exc:
                sys.stderr.write(f"leftover {pid} could not be stopped: {exc}\n")


def jsonl(path: Path) -> list:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def posix_path(text: str) -> str:
    return str(text).replace("\\", "/")
