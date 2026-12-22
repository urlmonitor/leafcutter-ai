"""
MODULE: unit_tests/scripts/sync_with_main/_sync_step_support.py
GOAL: Shared fixtures for the BO-4500d catch-up step tests (templates/scripts/sync_with_main.py and
    its answer reader templates/scripts/sync_with_main_answer.py). Everything here builds REAL git
    repositories (a local bare origin, a seed clone that plays "the team", and the workspace) and
    runs the step as a subprocess with an argument list and no shell. Nothing imports the step, so a
    missing step is reported as a failed assertion at the point of use (an assertion red), never as
    an import error.

Contract these tests pin (the coder builds to it):
  * answer: ONE JSON object on stdout, keys per config/sync_step.json ``answer_keys``;
  * config/sync_step.json top-level keys read by the tests: ``answer_version`` (int), ``statuses``
    (list or object keyed by status), ``answer_keys`` (object key -> value when not applicable),
    ``reason_codes`` (object family -> list of codes), ``check_source_locations`` (list of paths or
    directory prefixes);
  * the step finds its config at ``<scripts dir>/../../config/sync_step.json`` (source tree) or
    ``<scripts dir>/../config/sync_step.json`` (deployed layout), like commit_step_config.py;
  * the answer reader is ``sync_with_main_answer.py``: answer text on stdin, ONE JSON decision on
    stdout with keys ``decision`` (continue | hand_off_resolver | hand_off_check | stop),
    ``reason``, ``reason_code``, ``payload``.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _sync_step_wrapper import AUDIT_BLANK, AUDIT_FAIL, AUDIT_FLAGS, Wrapper  # noqa: E402,F401

REPO_ROOT = Path(__file__).resolve().parents[3]
STEP = REPO_ROOT / "templates" / "scripts" / "sync_with_main.py"
READER = REPO_ROOT / "templates" / "scripts" / "sync_with_main_answer.py"
CONFIG = REPO_ROOT / "config" / "sync_step.json"
PAGE = REPO_ROOT / "docs" / "reference" / "sync-with-main-step.md"

HEX40 = set("0123456789abcdef")
CARD = "docs/agents/cards/card.md"
DEFAULT_FILES = {
    "README.md": "readme\n",
    "src/a.py": "".join(f"L{i}\n" for i in range(1, 11)),
    "src/b.py": "b0\n",
    "src/d.py": "d0\n",
    "docs/x.md": "x1\nx2\n",
}


def _fail(message: str) -> None:
    """Fail the calling test with an AssertionError (an assertion red, never an import error)."""
    raise AssertionError(message)


def lines(prefix: str, count: int, start: int = 1) -> str:
    """``count`` unique lines ``<prefix><n>``."""
    return "".join(f"{prefix}{n}\n" for n in range(start, start + count))


def is_sha(value: object) -> bool:
    return isinstance(value, str) and len(value) == 40 and set(value) <= HEX40


def base_env(extra: dict | None = None) -> dict:
    """A scrubbed environment: no engine, agent or relay variable, a fixed git identity."""
    home = Path(os.environ.get("TMPDIR", "/tmp")) / "sync-step-home"
    home.mkdir(parents=True, exist_ok=True)
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(home),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "Fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    }
    env.update(extra or {})
    return env


def git(cwd, *args, check: bool = True, env: dict | None = None, text: bool = True, input=None):
    """Run real git for fixture work (never through a wrapper)."""
    proc = subprocess.run(["git", *args], cwd=str(cwd), env=base_env(env), capture_output=True,
                          text=text, check=False, input=input)
    if check and proc.returncode != 0:
        _fail(f"fixture git {args} failed in {cwd}: {proc.stderr}")
    return proc


def out(cwd, *args) -> str:
    return git(cwd, *args).stdout.strip()


def tree_digest(root: Path, skip=(".git",)) -> str:
    """Digest of every file name and byte below ``root`` (skipping ``skip`` top-level names)."""
    h = hashlib.sha256()
    for path in sorted(Path(root).rglob("*")):
        rel = path.relative_to(root)
        if rel.parts and rel.parts[0] in skip:
            continue
        if path.is_file():
            h.update(str(rel).encode() + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()


class Run:
    """One call of the step: the process plus the parsed answer (asserted on first use)."""

    def __init__(self, proc: subprocess.CompletedProcess):
        self.proc = proc
        self.out = proc.stdout
        self.err = proc.stderr
        self._ans: dict | None = None

    @property
    def ans(self) -> dict:
        if self._ans is None:
            if not self.out.strip():
                _fail(f"step printed no answer (exit {self.proc.returncode}); stderr: {self.err[-600:]}")
            try:
                parsed = json.loads(self.out)
            except ValueError as exc:
                _fail(f"stdout is not exactly one JSON object ({exc}): {self.out[:400]!r}")
            assert isinstance(parsed, dict), f"answer is not an object: {self.out[:200]!r}"
            self._ans = parsed
        return self._ans

    def __getitem__(self, key: str):
        return self.ans[key]


HOOK_RECORD = "#!/bin/sh\necho ran >> {log}\nexit 0\n"
HOOK_ALLOWLIST = """#!/bin/sh
echo ran >> {log}
if [ -f bad.txt ]; then
  if ! grep -qx 'bad.txt' .allowlist 2>/dev/null; then
    echo "fixture-allowlist-check...................................................Failed"
    echo "- hook id: fixture-allowlist-check"
    echo "- exit code: 1"
    echo
    echo "bad.txt is not allowed"
    exit 1
  fi
fi
exit 0
"""


class World:
    """A bare origin, a seed clone (the team's pushes) and the workspace on a feature branch."""

    def __init__(self, tmp_path, *, files: dict | None = None, branch: str = "feature/x",
                 default: str = "main", hook: str | None = "record"):
        self.tmp = Path(tmp_path)
        self.tmp.mkdir(parents=True, exist_ok=True)
        self.origin = self.tmp / "origin.git"
        self.seed_dir = self.tmp / "seed"
        self.ws = self.tmp / "ws"
        self.log = self.tmp / "hook.log"
        self.default = default
        self.branch = branch
        self.m1 = self.f1 = self.m2 = self.lossy_merge = self.bad = ""  # set by the sc_* scenario builders
        git(self.tmp, "init", "--bare", "-b", default, str(self.origin))
        git(self.tmp, "init", "-b", default, str(self.seed_dir))
        for repo in (self.seed_dir,):
            git(repo, "config", "user.name", "Fixture")
            git(repo, "config", "user.email", "fixture@example.invalid")
        git(self.seed_dir, "remote", "add", "origin", str(self.origin))
        self._apply(self.seed_dir, files if files is not None else DEFAULT_FILES)
        git(self.seed_dir, "add", "-A")
        git(self.seed_dir, "commit", "--no-verify", "-m", "M0")
        git(self.seed_dir, "push", "-u", "origin", default)
        self.m0 = out(self.seed_dir, "rev-parse", "HEAD")
        git(self.tmp, "clone", str(self.origin), str(self.ws))
        git(self.ws, "config", "user.name", "Fixture")
        git(self.ws, "config", "user.email", "fixture@example.invalid")
        git(self.ws, "checkout", "-b", branch)
        self.hooks = self.ws / ".git" / "hooks"
        self.install_hook(hook)

    # ---- fixture plumbing -------------------------------------------------------------------
    @staticmethod
    def _apply(repo: Path, files: dict) -> None:
        for rel, content in files.items():
            path = Path(repo) / rel
            if content is None:
                if path.exists():
                    path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content if isinstance(content, bytes) else content.encode())

    def install_hook(self, kind: str | None) -> None:
        target = self.hooks / "pre-commit"
        if target.exists():
            target.unlink()
        if kind is None:
            return
        body = {"record": HOOK_RECORD, "allowlist": HOOK_ALLOWLIST}[kind].format(log=self.log)
        self.hooks.mkdir(parents=True, exist_ok=True)
        target.write_text(body)
        target.chmod(0o755)

    def seed(self, files: dict, msg: str = "main change") -> str:
        """A commit by the team on origin's default branch."""
        self._apply(self.seed_dir, files)
        git(self.seed_dir, "add", "-A")
        git(self.seed_dir, "commit", "--no-verify", "-m", msg)
        git(self.seed_dir, "push", "origin", self.default)
        return out(self.seed_dir, "rev-parse", "HEAD")

    def commit(self, files: dict, msg: str = "own change") -> str:
        """An ordinary commit on the workspace branch."""
        self._apply(self.ws, files)
        git(self.ws, "add", "-A")
        git(self.ws, "commit", "--no-verify", "-m", msg)
        return self.head()

    def write(self, files: dict) -> None:
        self._apply(self.ws, files)

    def stage(self, *paths: str) -> None:
        git(self.ws, "add", "--", *paths)

    def sh(self, *args, check: bool = True):
        return git(self.ws, *args, check=check)

    def fetch(self) -> None:
        git(self.ws, "fetch", "origin")

    def merge_in(self, files: dict | None = None, msg: str = "earlier merge") -> str:
        """Merge origin's default branch into the workspace, then force the resulting tree.

        ``files`` overrides paths in the result (None deletes), so a lossy earlier merge is real
        history: a genuine two-parent commit whose tree lacks lines or files of the tip.
        """
        self.fetch()
        git(self.ws, "merge", "--no-commit", "--no-ff", f"origin/{self.default}", check=False)
        self._apply(self.ws, files or {})
        git(self.ws, "add", "-A")
        git(self.ws, "commit", "--no-verify", "-m", msg)
        return self.head()

    # ---- reading state ----------------------------------------------------------------------
    def head(self) -> str:
        return out(self.ws, "rev-parse", "HEAD")

    def rev(self, ref: str) -> str:
        return out(self.ws, "rev-parse", ref)

    def tip(self) -> str:
        """Origin's default branch tip right now."""
        return out(self.origin, "rev-parse", self.default)

    def parents(self, ref: str = "HEAD") -> list[str]:
        return out(self.ws, "rev-list", "--parents", "-n", "1", ref).split()[1:]

    def merge_head(self) -> str | None:
        proc = git(self.ws, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False)
        return proc.stdout.strip() or None

    def hook_lines(self) -> int:
        return len(self.log.read_text().splitlines()) if self.log.is_file() else 0

    def origin_refs(self) -> str:
        return out(self.origin, "for-each-ref")

    def show(self, rev: str, path: str) -> str:
        return git(self.ws, "show", f"{rev}:{path}").stdout

    def snapshot(self) -> dict:
        return {
            "head": self.head(),
            "merge_head": self.merge_head(),
            "index": out(self.ws, "ls-files", "-s"),
            "status": out(self.ws, "status", "--porcelain"),
            "files": tree_digest(self.ws),
            "stash": out(self.ws, "stash", "list"),
            "origin": self.origin_refs(),
            "local_origin_ref": git(self.ws, "rev-parse", "-q", "--verify", f"refs/remotes/origin/{self.default}",
                                    check=False).stdout.strip(),
        }

    def unmerged(self) -> list[str]:
        return sorted(out(self.ws, "diff", "--name-only", "--diff-filter=U").splitlines())

    def commits(self) -> list[str]:
        return out(self.ws, "rev-list", "HEAD").splitlines()

    # ---- running the step -------------------------------------------------------------------
    def run(self, *args: str, env: dict | None = None, cwd=None, wrapper: Wrapper | None = None,
            workspace: bool = True, script: Path | None = None) -> Run:
        argv = [sys.executable, str(script or STEP)]
        if workspace:
            argv += ["--workspace", str(self.ws)]
        argv += list(args)
        merged = dict(env or {})
        if wrapper is not None:
            merged["PATH"] = wrapper.env()["PATH"]
        proc = subprocess.run(argv, cwd=str(cwd or self.ws), env=base_env(merged), capture_output=True,
                              text=True, check=False, timeout=180)
        return Run(proc)


def run_reader(text: str, script: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script or READER)], input=text, env=base_env(),
                          capture_output=True, text=True, check=False, timeout=60)


def decision(text: str) -> dict:
    """Run the answer reader over ``text`` and return its one decision object (asserted)."""
    proc = run_reader(text)
    if not proc.stdout.strip():
        _fail(f"reader printed nothing (exit {proc.returncode}); stderr: {proc.stderr[-400:]}")
    try:
        parsed = json.loads(proc.stdout)
    except ValueError:
        _fail(f"reader stdout is not one JSON object: {proc.stdout[:300]!r}")
    assert isinstance(parsed, dict), parsed
    return parsed


def load_config() -> dict:
    assert CONFIG.is_file(), "config/sync_step.json must exist (the step's one vocabulary file)"
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def flat_codes(config: dict) -> list[str]:
    return [c for codes in config["reason_codes"].values() for c in codes]


def make_layout(tmp: Path, config_mutator=None, with_config: bool = True) -> Path:
    """Lay the step out like a consumer install: <root>/scripts/sync_*.py and <root>/config/.

    Copies the step files from the source tree (never runs build.py). ``config_mutator`` edits the
    parsed config before it is written; ``with_config=False`` leaves the config out.
    """
    root = Path(tmp) / "consumer"
    (root / "scripts").mkdir(parents=True)
    (root / "config").mkdir(parents=True)
    sources = sorted(STEP.parent.glob("sync_*.py"))
    assert STEP in sources, "templates/scripts/sync_with_main.py must exist"
    for src in sources:
        shutil.copy2(src, root / "scripts" / src.name)
    if with_config:
        cfg = load_config()
        if config_mutator is not None:
            cfg = config_mutator(cfg) or cfg
        (root / "config" / "sync_step.json").write_text(json.dumps(cfg), encoding="utf-8")
    return root / "scripts" / "sync_with_main.py"


# ---- the scenarios the records share -------------------------------------------------------------

def resolve_keep_both(w: World) -> None:
    """What a resolver does for the standard conflict: keep both sides of both files, stage them."""
    w.write({
        "src/a.py": "L1\nL2\nM1-L3\nF1-L3\n" + lines("L", 7, 4),
        "docs/x.md": "M1-x1\nF1-x1\nx2\n",
    })
    w.stage("src/a.py", "docs/x.md")


def sc_conflict(tmp, *, extra_main: dict | None = None) -> World:
    """M1 and F1 change line 3 of src/a.py and line 1 of docs/x.md differently; M1 adds src/new.py."""
    w = World(tmp)
    a_m1 = "L1\nL2\nM1-L3\n" + lines("L", 7, 4)
    a_f1 = "L1\nL2\nF1-L3\n" + lines("L", 7, 4)
    w.m1 = w.seed({"src/a.py": a_m1, "docs/x.md": "M1-x1\nx2\n", "src/new.py": "new\n", **(extra_main or {})}, "M1")
    w.f1 = w.commit({"src/a.py": a_f1, "docs/x.md": "F1-x1\nx2\n"}, "F1")
    return w


def sc_up_to_date(tmp, *, stale_ref: bool = False, hook: str | None = "record") -> World:
    w = World(tmp, hook=hook)
    w.m1 = w.seed({"src/b.py": "b1\n"}, "M1")
    w.commit({"src/own.py": "own\n"}, "F1")
    w.merge_in()
    if stale_ref:
        w.sh("update-ref", f"refs/remotes/origin/{w.default}", w.m0)
    return w


def sc_merged(tmp, *, branch: str = "feature/x", default: str = "main") -> World:
    w = World(tmp, branch=branch, default=default)
    w.m1 = w.seed({"src/b.py": "b1\n"}, "M1")
    w.f1 = w.commit({"src/own.py": "own\n"}, "F1")
    return w


def sc_lossy(tmp, *, advance: bool = True, card: str = CARD, hook: str | None = "record") -> World:
    """An earlier merge of M1 dropped 42 of the card's 43 lines; origin then moves to M2 (src/d.py)."""
    files = {**DEFAULT_FILES, card: "c1\n"}
    w = World(tmp, files=files, hook=hook)
    w.m1 = w.seed({card: lines("c", 43)}, "M1")
    w.f1 = w.commit({"src/own.py": "own\n"}, "F1")
    w.lossy_merge = w.merge_in({card: "c1\n"}, "earlier lossy merge of M1")
    w.m2 = w.seed({"src/d.py": "d2\n"}, "M2") if advance else w.m1
    return w


def sc_hook_failed(tmp) -> World:
    """Origin adds bad.txt; the branch's F1 added .allowlist without bad.txt; the check refuses."""
    w = World(tmp, hook="allowlist")
    w.bad = "bad content\n"
    w.m1 = w.seed({"bad.txt": w.bad}, "M1 adds bad.txt")
    w.f1 = w.commit({".allowlist": "ok.txt\n"}, "F1 adds .allowlist")
    return w


def sc_refused_main(tmp) -> World:
    w = World(tmp)
    w.m1 = w.seed({"src/b.py": "b1\n"}, "M1")
    w.sh("checkout", "main")
    return w


def sc_narrowed(tmp) -> World:
    """The workspace's fetch rule maps no branch of main: `git fetch origin main` leaves origin/main at M0."""
    w = World(tmp, files={**DEFAULT_FILES, CARD: "c1\n"})
    w.commit({"src/own.py": "own\n"}, "F1")
    w.sh("config", "remote.origin.fetch", "+refs/heads/never-mapped:refs/remotes/origin/never-mapped")
    w.m1 = w.seed({CARD: lines("c", 43)}, "M1")
    return w


SIX: dict[str, Callable[..., World]] = {
    "up_to_date": sc_up_to_date,
    "merged": sc_merged,
    "conflict": sc_conflict,
    "deletions_found": sc_lossy,
    "hook_failed": sc_hook_failed,
    "refused": sc_refused_main,
}


def six_runs(tmp_path) -> dict[str, Run]:
    """Build the six repositories of BO-4500d-1 and run the step in each."""
    runs = {}
    for status, build in SIX.items():
        runs[status] = build(Path(tmp_path) / status).run()
    return runs


def standard_conflict_answer(tmp) -> tuple[World, Run]:
    w = sc_conflict(tmp)
    return w, w.run()


def sc_markers(tmp) -> tuple[World, Run]:
    """After a conflict answer on [docs/x.md, src/a.py]: docs/x.md resolved cleanly, src/a.py staged but
    still holding conflict markers. Returns the workspace and the answer of the first (conflict) call."""
    w = sc_conflict(tmp)
    first = w.run()
    assert first["status"] == "conflict", first.ans
    w.write({
        "docs/x.md": "M1-x1\nF1-x1\nx2\n",
        "src/a.py": "L1\nL2\n<<<<<<< HEAD\nF1-L3\n=======\nM1-L3\n>>>>>>> origin/main\n" + lines("L", 7, 4),
    })
    w.stage("docs/x.md", "src/a.py")
    return w, first


def run_in(ws, *args: str, cwd=None, env: dict | None = None) -> Run:
    """Run the step against any workspace path (no World needed)."""
    proc = subprocess.run([sys.executable, str(STEP), "--workspace", str(ws), *args], cwd=str(cwd or ws),
                          env=base_env(env), capture_output=True, text=True, check=False, timeout=180)
    return Run(proc)


def empty_origin_workspace(tmp) -> Path:
    """A workspace on feature/x whose origin is an empty bare repository (no default branch exists)."""
    tmp = Path(tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    origin = tmp / "empty.git"
    git(tmp, "init", "--bare", "-b", "main", str(origin))
    ws = tmp / "ws"
    git(tmp, "clone", str(origin), str(ws), check=False)
    git(ws, "config", "user.name", "Fixture")
    git(ws, "config", "user.email", "fixture@example.invalid")
    git(ws, "checkout", "-b", "feature/x")
    (ws / "a.txt").write_text("a\n")
    git(ws, "add", "-A")
    git(ws, "commit", "--no-verify", "-m", "F1")
    hook = ws / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 0\n")
    hook.chmod(0o755)
    return ws
