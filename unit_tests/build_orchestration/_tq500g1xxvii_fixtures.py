"""
MODULE: unit_tests/build_orchestration/_tq500g1xxvii_fixtures.py
GOAL: Shared REAL sandbox for the TQ-500g-1-xxvii tests (altered code is applied and run only
    in a throwaway copy outside the workspace; the workspace never holds a wrong version).
BUSINESS CONTEXT: The workspace is a real git repo whose work is UNCOMMITTED: refresh_config.py
    changed, retry_rules.py new and untracked, plus ignored files (.env, generated/, .venv/).
    Test T1 finds the code from its own file's place and reports, to a log OUTSIDE the work
    tree, where it ran and what it saw. The workspace itself is only ever looked at by a
    ``python -I -S`` child (no inherited import path), so watching it is not "running the
    workspace's code". The AC store is written with yaml.safe_dump, manifests with json.dump.
ARCHITECTURE: Not a test file (leading underscore). The runner is driven through its CLI. A
    ``sitecustomize.py`` written into the sandbox injects faults into the RUNNER process only
    (a clone that cannot start, an interrupt, a folder that cannot be removed, a file reported
    as very large, a pytest launch that raises); each switch is an environment variable.
"""

from __future__ import annotations

import difflib
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1_fixtures as g1

AC_ID = "TQ-9127"
WV_DROP = g1.WV_DROP
T1 = "test_t1_retry_gate_blocks_refresh"
LIMIT_ENV = "LEAFCUTTER_WRONG_VERSION_COPY_LIMIT_MB"
ENV_TEXT = "TQ_SECRET=from-the-ignored-env-file\n"
TARGET = "refresh_config.py"

BASE = 'def refresh_config(refresh_due, retry_due):\n    if refresh_due:\n        return "refresh"\n    return "skip"\n'
FIX = ('from retry_rules import LABEL\n\n\ndef refresh_config(refresh_due, retry_due):\n'
       '    if refresh_due and retry_due:\n        return LABEL\n    return "skip"\n')
ALTERED = FIX.replace("if refresh_due and retry_due:", "if refresh_due:  # altered: retry_due dropped")
RULES = 'LABEL = "refresh"\n'

# Run by ``python -I -S``: argv = workspace, expected-manifest file.
OBSERVER = """
import hashlib, json, os, subprocess, sys
work, expected_file = sys.argv[1], sys.argv[2]
skip = {".git", "__pycache__", ".pytest_cache", ".leafcutter"}
found = {}
for folder, dirs, files in os.walk(work):
    dirs[:] = [d for d in dirs if d not in skip]
    for name in files:
        path = os.path.join(folder, name)
        with open(path, "rb") as fh:
            found[os.path.relpath(path, work).replace(os.sep, "/")] = hashlib.sha256(fh.read()).hexdigest()
with open(expected_file, encoding="utf-8") as fh:
    expected = json.load(fh)
env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
env["GIT_OPTIONAL_LOCKS"] = "0"
status = subprocess.run(["git", "status", "--porcelain"], cwd=work, capture_output=True, text=True, env=env).stdout
diff = sorted(r for r in set(found) | set(expected["files"]) if found.get(r) != expected["files"].get(r))
print(json.dumps({"diff": diff, "status_same": status == expected["status"], "target": found.get("refresh_config.py")}))
"""

_T1_FILE = '''\
import hashlib, json, os, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import refresh_config as rc
WORK, STATE, ASWRITTEN, OBSERVER = @CONSTS@


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def test_t1_retry_gate_blocks_refresh():
    # covers: @AC@
    state = Path(STATE)
    mode = (state / "mode.txt").read_text(encoding="utf-8")
    altered = _sha(ROOT / "refresh_config.py") != ASWRITTEN
    seen = subprocess.run([sys.executable, "-I", "-S", "-c", OBSERVER, WORK, str(state / "expected.json")],
                          capture_output=True, text=True, timeout=60)
    env_file = ROOT / ".env"
    record = {
        "root": str(ROOT), "module": str(Path(rc.__file__).resolve()), "altered": altered,
        "target": _sha(ROOT / "refresh_config.py"), "rules": _sha(ROOT / "retry_rules.py"),
        "env": env_file.read_text(encoding="utf-8") if env_file.is_file() else None,
        "generated": (ROOT / "generated" / "data.json").is_file(), "venv": (ROOT / ".venv").exists(),
        "workspace": json.loads(seen.stdout) if seen.returncode == 0 else {"error": seen.stderr[-400:]},
    }
    with open(state / "runlog.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\\n")
    if altered and mode == "block":
        end = time.time() + 150
        while not (state / "release.marker").exists() and time.time() < end:
            time.sleep(0.1)
    if altered and mode == "interrupt":
        (state / "interrupt.trigger").write_text("now", encoding="utf-8")
        time.sleep(3)
    assert mode != "baseline_fail", "failing on the code as written"
    assert rc.refresh_config(*((False, True) if mode == "weak" else (True, False))) == "skip"
'''

_SITE = '''\
import os, sys

if any(n in " ".join(getattr(sys, "orig_argv", [])) for n in ("wrong_version_runner.py", "wrong_version_writer.py")):
    import functools, json, shutil, subprocess, threading, time, _thread

    def _note(path, text):
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(text) + "\\n")

    if os.environ.get("TQ_XXVII_FAIL_CLONE"):
        _init = subprocess.Popen.__init__

        def _popen(self, args, *a, **kw):
            words = args.split() if isinstance(args, str) else [str(x) for x in args]
            if "clone" in words and "--shared" in words:
                _note(os.environ["TQ_XXVII_FAIL_CLONE"], words)
                raise OSError(28, "No space left on device (injected: the clone cannot start)")
            _init(self, args, *a, **kw)

        subprocess.Popen.__init__ = _popen

    trigger = os.environ.get("TQ_XXVII_TRIGGER")
    if trigger:
        def _watch():
            while not os.path.exists(trigger):
                time.sleep(0.05)
            _thread.interrupt_main()

        threading.Thread(target=_watch, daemon=True).start()

    work = os.environ.get("TQ_XXVII_STUCK_OUTSIDE")
    if work:
        _rmtree = shutil.rmtree
        _inside = os.path.normcase(os.path.realpath(work)) + os.sep

        @functools.wraps(_rmtree)
        def _stuck(path, *a, **kw):
            full = os.path.realpath(path)
            only = os.environ.get("TQ_XXVII_STUCK_ONLY")
            if only and os.path.normcase(full) != os.path.normcase(os.path.realpath(only)):
                return _rmtree(path, *a, **kw)
            if not (os.path.normcase(full) + os.sep).startswith(_inside):
                if any("refresh_config.py" in files for _d, _s, files in os.walk(full)):
                    _note(os.environ["TQ_XXVII_REFUSED"], full)
                    raise PermissionError(13, "locked (injected)", full)
            return _rmtree(path, *a, **kw)

        shutil.rmtree = _stuck

    boom = os.environ.get("TQ_XXVII_RAISE")
    if boom:
        _start = subprocess.Popen.__init__  # test runs start by Popen, behind the guard (_wvg_tree)

        def _raising(self, args, *a, **kw):
            if isinstance(args, (list, tuple)) and "pytest" in args and "-v" in args:
                _note(os.environ["TQ_XXVII_RAISED"], boom)
                raise {"RuntimeError": RuntimeError, "KeyboardInterrupt": KeyboardInterrupt}[boom]("injected")
            _start(self, args, *a, **kw)

        subprocess.Popen.__init__ = _raising

    fake = os.environ.get("TQ_XXVII_FAKE_SIZE")
    if fake:
        size = int(fake)
        _stat, _lstat, _scandir = os.stat, os.lstat, os.scandir

        def _named(path):
            return isinstance(path, (str, os.PathLike)) and str(os.fspath(path)).endswith("huge.bin")

        class _Sized:
            def __init__(self, real):
                self._real = real
                self.st_size = size

            def __getattr__(self, name):
                return getattr(self._real, name)

            def __getitem__(self, index):
                return size if index == 6 else self._real[index]

        class _Entry:
            def __init__(self, real):
                self._real = real

            def __getattr__(self, name):
                return getattr(self._real, name)

            def __fspath__(self):
                return self._real.path

            def stat(self, *a, **kw):
                return _Sized(self._real.stat(*a, **kw))

        class _Scan:
            def __init__(self, real):
                self._real = real

            def __iter__(self):
                return self

            def __next__(self):
                entry = next(self._real)
                return _Entry(entry) if entry.name in ("huge.bin", b"huge.bin") else entry

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self._real.close()

            def close(self):
                self._real.close()

        os.stat = lambda p, *a, **kw: _Sized(_stat(p, *a, **kw)) if _named(p) else _stat(p, *a, **kw)
        os.lstat = lambda p, *a, **kw: _Sized(_lstat(p, *a, **kw)) if _named(p) else _lstat(p, *a, **kw)
        os.scandir = lambda *a: _Scan(_scandir(*a))
'''


def wb(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def inside(path: str | Path, folder: Path) -> bool:
    """True when *path* is *folder* or lies inside it."""
    child = os.path.normcase(os.path.realpath(path))
    parent = os.path.normcase(os.path.realpath(folder))
    return child == parent or child.startswith(parent + os.sep)


@dataclass
class Box:
    root: Path
    work: Path
    state: Path
    ac_root: Path
    base_sha: str
    manifest: Path
    site: Path
    as_written: bytes

    @property
    def gate_dir(self) -> Path:
        git_dir = gitfx.run_git(["rev-parse", "--absolute-git-dir"], cwd=self.work).strip()
        return Path(git_dir) / "leafcutter" / "wrong-version-runs"

    def mode(self, name: str) -> None:
        wb(self.state / "mode.txt", name)

    def log(self) -> list[dict]:
        return g1.jsonl(self.state / "runlog.jsonl")

    def clear_log(self) -> None:
        (self.state / "runlog.jsonl").unlink(missing_ok=True)

    def workspace(self) -> dict[str, str]:
        return g1.tree_digest(self.work)

    def outside_runs(self) -> list[dict]:
        return [r for r in self.log() if not inside(r["root"], self.work)]


def noted_folders(path: Path) -> list[str]:
    """The folders the injected ``rmtree`` refused: the site hook notes one JSON string per line."""
    entries: list[object] = list(g1.jsonl(path))
    folders = [entry for entry in entries if isinstance(entry, str)]
    assert len(folders) == len(entries), f"not every note is a folder path: {entries}"
    return folders


def build_box(root: Path, *, tests: dict[str, str] | None = None, spec: list[dict] | None = None,
              ignored: dict[str, bytes] | None = None) -> Box:
    """Build the sandbox; ``tests`` replaces T1's file with ``{relative name: text with @WORK@}``."""
    extra = ignored or {}
    folders = sorted({rel.split("/")[0] + "/" for rel in extra})
    ignore = "__pycache__/\n.pytest_cache/\n.env\ngenerated/\n.venv/\n" + "".join(f + "\n" for f in folders)
    work, _seed = gitfx.make_worktree(root, {".gitignore": ignore, "README.md": "sandbox\n"})
    wb(work / TARGET, BASE)  # bytes: a text-mode write gives CRLF on Windows
    base_sha = gitfx.commit_all(work, "base refresh_config")
    state, site = root / "state", root / "site"
    wb(state / "mode.txt", "pass")
    wb(work / TARGET, FIX)
    wb(work / "retry_rules.py", RULES)
    wb(work / ".env", ENV_TEXT)
    wb(work / "generated" / "data.json", '{"ready": true}\n')
    wb(work / ".venv" / "marker.txt", "a virtual environment is never copied\n")
    for rel, data in extra.items():
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_bytes(data)
    if tests is None:
        consts = repr((str(work), str(state), g1.sha(FIX.encode("utf-8")), OBSERVER))
        tests = {"test_refresh.py": _T1_FILE.replace("@CONSTS@", consts)}
    for name, text in tests.items():
        wb(work / "fx_tests" / name, text.replace("@WORK@", repr(str(work))).replace("@AC@", AC_ID))
    ac_root = root / "ac_store"
    scope = [TARGET, "fx_tests/test_refresh.py"]
    gitfx.write_ac_yaml(ac_root, AC_ID, spec or [{"name": T1, "must_catch": [WV_DROP], "in_scope_files": scope}])
    wb(site / "sitecustomize.py", _SITE)
    copy = root / "altered" / "drop_refresh_config.py"
    wb(copy, ALTERED)
    diff = "".join(difflib.unified_diff(FIX.splitlines(True), ALTERED.splitlines(True), "a/" + TARGET, "b/" + TARGET))
    entry = {"name": WV_DROP, "status": "prepared", "reason": None, "diff": diff,
             "files": [{"path": TARGET, "altered_copy": str(copy)}]}
    manifest = state / "alterations.json"
    manifest.write_text(json.dumps({"work_key": "tq-9127-fx", "entries": [entry]}), encoding="utf-8")
    box = Box(root, work, state, ac_root, base_sha, manifest, site, FIX.encode("utf-8"))
    files = {rel: digest for rel, digest in box.workspace().items()
             if digest != "<dir>" and not rel.startswith(".leafcutter")}
    status = gitfx.run_git(["status", "--porcelain"], cwd=work)
    wb(state / "expected.json", json.dumps({"files": files, "status": status}))
    return box


def env(box: Box, **extra: str) -> dict:
    base = g1._env()  # noqa: SLF001 -- the one shared runner environment
    base.pop(LIMIT_ENV, None)
    base["PYTHONPATH"] = os.pathsep.join([str(box.site), *([base["PYTHONPATH"]] if base.get("PYTHONPATH") else [])])
    base.update(extra)
    return base


def run_cmd(box: Box) -> list[str]:
    return [sys.executable, str(g1.RUNNER), "run", "--ac-ids", AC_ID, "--test-root", str(box.work / "fx_tests"),
            "--ac-root", str(box.ac_root), "--base-ref", box.base_sha, "--alterations", str(box.manifest)]


def run(box: Box, **extra_env: str):
    """Run the runner CLI; return ``(CompletedProcess, verdict)``."""
    proc = subprocess.run(run_cmd(box), cwd=box.work, capture_output=True, text=True, timeout=420,
                          env=env(box, **extra_env))
    return proc, g1.parse_json(proc)


def start_blocked(box: Box, limit: float = 150.0) -> subprocess.Popen:
    """Start ``run`` and return once T1 is running (and blocked) under an alteration."""
    box.mode("block")
    with (box.state / "runner.log").open("w") as log:
        proc = subprocess.Popen(run_cmd(box), cwd=box.work, stdout=log, stderr=log, env=env(box),
                                start_new_session=sys.platform != "win32")
    end = time.time() + limit
    while time.time() < end:
        if (box.state / "runlog.jsonl").exists() and '"altered": true' in (box.state / "runlog.jsonl").read_text(encoding="utf-8"):
            return proc
        if proc.poll() is not None:
            msg = f"runner exited ({proc.returncode}) before T1 ran under a wrong version"
            raise AssertionError(msg)
        time.sleep(0.1)
    g1.kill_tree(proc)
    msg = "T1 never ran under a wrong version"
    raise AssertionError(msg)


def wrong_rows(verdict: dict, test: str | None = None) -> list[dict]:
    """The rows of wrong versions (the baseline and scope rows carry an empty name)."""
    return [r for r in g1.rows(verdict, test) if r.get("wrong_version")]


def judged(verdict: dict) -> list[dict]:
    """Rows that claim a wrong version was caught or survived."""
    return [r for r in wrong_rows(verdict) if r["result"] in ("caught", "survived")]
