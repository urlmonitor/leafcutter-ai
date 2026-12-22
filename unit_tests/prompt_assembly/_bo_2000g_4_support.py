"""
MODULE: unit_tests/prompt_assembly/_bo_2000g_4_support.py
COVERS: BO-2000g-4 and BO-2000g-4-i -- the scratch-repository harness that commits through the
    REAL deployed check-feedback-id hook, run by a real ``git commit``. Holds no tests.

GOAL: ``create(tmp_path, layout)`` builds a scratch git repository whose pre-commit hook is the
    layout's own check-feedback-id stanza (copied from the layout's generated pre-commit config,
    never retyped), with the deployed commit-guardian directory copied to the same relative path
    so the stanza's entry runs unchanged. ``ScratchRepo.append_and_commit`` appends lines to the
    scratch ticket, stages them and runs ``git commit``: a refused commit leaves the working tree
    and the index as they were. ``Submitter`` runs the DEPLOYED submit_feedback.py, confined to a
    declared sink inside tmp_path.

READ-ONLY: the shared layout is only ever read; every write lands under the caller's tmp_path. No
    build.py is spawned. A missing layout, hook or submission script raises ``LayoutError`` (an
    AssertionError): the proof fails, it never skips.

NO BYPASS: every commit omits ``--no-verify``; SKIP, PRE_COMMIT_*, GIT_* (so GIT_COMMIT_MSG and
    every hooks-path override too) and COMMIT_EDITMSG are removed from the environment, the
    user-level git configuration is replaced by an empty file, and no commit message carries a
    bypass token. ``mutation`` builds the deliberately broken harness copies BO-2000g-4-i needs.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn

import yaml

HOOK_ID = "check-feedback-id"
HOOK_SCRIPT = "check_feedback_id.py"
TICKET_REL = "tickets/00_inbox/TICKET-demo.md"
OUTSIDE_REL = "docs/TICKET-demo.md"
MUTATIONS = ("no_hook", "ticket_outside", "skip_set")
STRIPPED_ENV = ("SKIP", "PRE_COMMIT_ALLOW_NO_CONFIG", "GIT_COMMIT_MSG", "COMMIT_EDITMSG")
RUN_TIMEOUT = 120


class LayoutError(AssertionError):
    """The shared layout, the deployed hook or the deployed submission script is missing."""


@dataclass(frozen=True)
class Layout:
    """The pieces of a deployed layout the proof reads."""

    root: Path
    out_root: Path
    hook_dir: Path
    guardian_rel: str
    stanza: dict[str, Any]


def _fail(message: str) -> NoReturn:
    raise LayoutError(message)


def locate_layout(layout: Path) -> Layout:
    """Find the deployed hook, its manifest stanza and the submission script; fail naming what is absent."""
    layout = Path(layout)
    if not layout.is_dir() or not any(layout.iterdir()):
        _fail(f"the shared reference layout is missing or empty: {layout}")
    for out_root in (layout / ".leafcutter", layout):
        hook_dir = out_root / "scripts" / "commit_guardian"
        if (hook_dir / HOOK_SCRIPT).is_file() and (hook_dir / "run_hook.py").is_file():
            break
    else:
        _fail(f"no deployed {HOOK_SCRIPT} (with run_hook.py) under {layout}")
    submit = out_root / "scripts" / "feedback" / "submit_feedback.py"
    if not submit.is_file():
        _fail(f"no deployed scripts/feedback/submit_feedback.py under {out_root}")
    return Layout(layout, out_root, hook_dir, hook_dir.relative_to(layout).as_posix(), _stanza(layout))


def _stanza(layout: Path) -> dict[str, Any]:
    for config in (layout / ".pre-commit-config.yaml", layout / ".leafcutter" / "pre-commit-config.yaml"):
        if config.is_file():
            data = yaml.safe_load(config.read_text(encoding="utf-8"))
            stanzas = {h["id"]: h for repo in data["repos"] for h in repo["hooks"]}
            if HOOK_ID in stanzas:
                return dict(stanzas[HOOK_ID])
    _fail(f"the layout's generated pre-commit config has no {HOOK_ID} stanza: {layout}")


def clean_env(tmp: Path, *, skip: str | None = None) -> dict[str, str]:
    """The environment every git and submission run gets: no bypass variable, no hooks-path override."""
    env = {
        k: v for k, v in os.environ.items()
        if k not in STRIPPED_ENV and not k.startswith(("GIT_", "PRE_COMMIT"))
    }
    empty_config = tmp / "empty-gitconfig"
    empty_config.write_text("", encoding="utf-8")
    python_dir = tmp / "bin"
    python_dir.mkdir(exist_ok=True)
    link = python_dir / "python"
    if not link.exists():
        link.symlink_to(sys.executable)
    (tmp / "tmpdir").mkdir(exist_ok=True)
    env.update({
        "GIT_CONFIG_GLOBAL": str(empty_config), "GIT_CONFIG_NOSYSTEM": "1",
        "PRE_COMMIT_HOME": str(tmp / "pre-commit-home"), "PATH": f"{python_dir}{os.pathsep}{env.get('PATH', '')}",
        "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(tmp / "tmpdir"),
    })
    if skip:
        env["SKIP"] = skip
    return env


def run(argv: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Run one command to completion with the given environment."""
    return subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=RUN_TIMEOUT, check=False)


@dataclass
class ScratchRepo:
    """A scratch repository with the deployed hook installed (unless the mutation says otherwise)."""

    root: Path
    ticket_rel: str
    env: dict[str, str]
    stanza: dict[str, Any]
    mutation: str | None = None
    commands: list[list[str]] = field(default_factory=list)

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Run ``git <args>`` in the scratch repository, recording the command."""
        self.commands.append(["git", *args])
        return run(["git", *args], self.root, self.env)

    def head(self) -> str:
        """The current HEAD commit id (empty before the first commit)."""
        done = run(["git", "rev-parse", "-q", "--verify", "HEAD"], self.root, self.env)
        return done.stdout.strip()

    def commit_count(self) -> int:
        """Number of commits reachable from HEAD."""
        return int(run(["git", "rev-list", "--count", "HEAD"], self.root, self.env).stdout.strip() or 0)

    def history_messages(self) -> str:
        """Every commit message in the scratch history."""
        return run(["git", "log", "--format=%B"], self.root, self.env).stdout

    def committed_ticket(self) -> str:
        """The ticket as committed at HEAD."""
        return run(["git", "show", f"HEAD:{self.ticket_rel}"], self.root, self.env).stdout

    def append_and_commit(self, entry_lines: list[str], message: str) -> dict[str, Any]:
        """Append the entry, stage it and ``git commit``; a refusal restores the tree and the index."""
        ticket = self.root / self.ticket_rel
        before = ticket.read_text(encoding="utf-8")
        head_before = self.head()
        gap = "" if before.endswith("\n\n") else "\n"
        ticket.write_text(before + gap + "\n".join(entry_lines) + "\n", encoding="utf-8")
        self.git("add", self.ticket_rel)
        done = self.git("commit", "-q", "-m", message)
        if done.returncode != 0:
            self.git("reset", "-q")
            ticket.write_text(before, encoding="utf-8")
        return {
            "committed": done.returncode == 0, "exit_code": done.returncode, "hook_output": done.stdout + done.stderr,
            "head_before": head_before, "head_after": self.head(),
        }


def create(tmp_path: Path, layout: Layout | Path, *, mutation: str | None = None) -> ScratchRepo:
    """Build the scratch repository: hook installed from the layout's stanza, ticket committed once."""
    if mutation is not None and mutation not in MUTATIONS:
        _fail(f"unknown harness mutation {mutation!r}")
    found = layout if isinstance(layout, Layout) else locate_layout(layout)
    root = tmp_path / "scratch"
    root.mkdir(parents=True)
    shutil.copytree(found.hook_dir, root / found.guardian_rel, ignore=shutil.ignore_patterns("__pycache__"))
    entry_path = [t for t in found.stanza["entry"].split() if t.endswith(HOOK_SCRIPT)]
    if not entry_path or not (root / entry_path[0]).is_file():
        _fail(f"the manifest entry {found.stanza['entry']!r} names a hook the layout does not hold at that path")
    env = clean_env(tmp_path, skip=HOOK_ID if mutation == "skip_set" else None)
    repo = ScratchRepo(root, OUTSIDE_REL if mutation == "ticket_outside" else TICKET_REL, env, found.stanza, mutation)
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.email", "bo2000g4@example.com")
    repo.git("config", "user.name", "BO-2000g-4 proof")
    (root / ".git" / "info" / "exclude").write_text(f"{found.guardian_rel}/\n__pycache__/\n", encoding="utf-8")
    (root / ".pre-commit-config.yaml").write_text(yaml.safe_dump({"repos": [{"repo": "local", "hooks": [found.stanza]}]}), encoding="utf-8")
    if mutation != "no_hook":
        installed = run(["pre-commit", "install", "--hook-type", "pre-commit"], root, env)
        if installed.returncode != 0:
            _fail(f"pre-commit install failed: {installed.stdout}{installed.stderr}")
    ticket = root / repo.ticket_rel
    ticket.parent.mkdir(parents=True, exist_ok=True)
    frontmatter = yaml.safe_dump({"id": "TICKET-demo", "status": "todo"})
    ticket.write_text(f"---\n{frontmatter}---\n\n# Demo ticket\n\n## Comments\n", encoding="utf-8")
    repo.git("add", "-A")
    first = repo.git("commit", "-q", "-m", "scratch ticket with an empty Comments section")
    if first.returncode != 0:
        _fail(f"the scratch repository's first commit failed: {first.stdout}{first.stderr}")
    return repo


def hook_passed(output: str, stanza: dict[str, Any]) -> bool:
    """True when pre-commit's own output shows the stanza's hook ran and Passed."""
    name = str(stanza["name"]).split("  #")[0].strip()
    return any(ln.startswith(name) and ln.rstrip().endswith("Passed") for ln in output.splitlines())


@dataclass(frozen=True)
class Submission:
    """One run of the deployed submit_feedback.py."""

    agent: str
    returncode: int
    stdout: str
    stderr: str
    sink: Path


class Submitter:
    """Runs the deployed submit_feedback.py from a copy of the layout, sink and TMPDIR inside tmp_path."""

    def __init__(self, tmp_path: Path, layout: Layout) -> None:
        self.project = tmp_path / "submit-project"
        out = self.project / ".leafcutter"
        for rel in ("scripts/feedback", "scripts/knowledge"):
            shutil.copytree(layout.out_root / rel, out / rel, ignore=shutil.ignore_patterns("__pycache__"))
        (out / "config").mkdir(parents=True)
        shutil.copy2(layout.out_root / "config" / "feedback_categories.yaml", out / "config" / "feedback_categories.yaml")
        log_root = self.project / "debugging" / "logs"
        log_root.mkdir(parents=True)
        declared = json.loads((layout.out_root / "config" / "knowledge_sink.json").read_text(encoding="utf-8"))
        moved = {k: str(log_root if k == "operational_log_root" else log_root / Path(v).name) for k, v in declared.items()}
        (out / "config" / "knowledge_sink.json").write_text(json.dumps(moved, indent=2) + "\n", encoding="utf-8")
        self.sink = Path(moved["feedback_sink"])
        self.script = out / "scripts" / "feedback" / "submit_feedback.py"
        self.env = clean_env(tmp_path)

    def submit(self, agent: str) -> Submission:
        """File one ``complete`` report for ``agent`` and return what the run printed."""
        argv = [sys.executable, "-B", str(self.script), "--ticket", TICKET_REL, "--phase", agent,
                "--category", "complete", "--note", "BO-2000g-4 proof run"]
        done = run(argv, self.project, self.env)
        return Submission(agent, done.returncode, done.stdout, done.stderr, self.sink)
