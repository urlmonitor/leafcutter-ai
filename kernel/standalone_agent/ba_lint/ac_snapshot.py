"""
MODULE: kernel.standalone_agent.ba_lint.ac_snapshot
GOAL: Stage proposed criteria in a throwaway complete copy of the consumer store taken at a
    pinned base, protecting occupied ids and the allowed scope, without touching the original.
BUSINESS CONTEXT: DK-700f-5-i. The lint loop judges the real staged change (drafts plus the
    deterministic parent back-link repair), never the consumer's own index or store.
ARCHITECTURE: open_snapshot() clones the workspace into a temporary directory, checks out the
    base revision, adds the bundled installed assets only where absent, and removes everything
    on every exit path. Snapshot.stage() checks scope before writing anything. The parent
    repair uses the installed surgical writer (scripts/ac_store/_rc_edit.py).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import NoReturn

import yaml

STORE = "docs/acceptance-criteria"
#: Installed assets the checkers read from the project root.
BUNDLED_ASSETS = ("config/ac_store_schema.json", "config/agent_registry.json")
_AC_ID = re.compile(r"[A-Za-z0-9]+(-[A-Za-z0-9]+)+")
_REPAIR = (
    "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
    "from _rc_edit import apply_edit; "
    "apply_edit(Path(sys.argv[2]), 'covered_by', ('append', sys.argv[3]))"
)


class ScopeBreach(Exception):  # noqa: N818 - public name pinned by the DK-700f-5 contract
    """A proposed record is outside the allowed scope or reuses an occupied id."""

    def __init__(self, offending: list[dict[str, str]]) -> None:
        """Hold the offending ids and the rule each one breaks."""
        super().__init__("; ".join(f"{o['id']}: {o['rule']}" for o in offending))
        self.offending = offending


class SnapshotError(Exception):
    """The snapshot, a bundled asset or a repair could not be prepared (a checker error)."""


def fail_snapshot(message: str) -> NoReturn:
    """Raise SnapshotError (single raise site)."""
    raise SnapshotError(message)


def clean_env() -> dict[str, str]:
    """The process environment without git redirections and hook test seams."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "HOOK_"))}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def run_process(command: list[str], cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Run one bounded subprocess; a launch failure or timeout is a SnapshotError."""
    try:
        return subprocess.run(
            command, cwd=cwd, env=env or clean_env(), capture_output=True, encoding="utf-8",
            errors="replace", timeout=120, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        fail_snapshot(f"Cannot run {command[0]}: {exc}")


def git(repo: Path, *args: str) -> str:
    """Run git in ``repo`` and return stdout; a failure is a SnapshotError."""
    done = run_process(["git", "-c", "core.autocrlf=false", "-c", "core.quotepath=false", *args], repo)
    if done.returncode != 0:
        fail_snapshot(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


@dataclass(frozen=True)
class Staged:
    """The staged diff (repo-relative POSIX paths) and the repair manifest entries."""

    files: list[str]
    repairs: list[dict[str, str]]


def _records(root: Path) -> dict[str, Path]:
    """Map every AC id in the store to its file."""
    found = {}
    for path in sorted((root / STORE).rglob("*.yaml")):
        if path.name == "index.yaml":
            continue
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, yaml.YAMLError) as exc:
            fail_snapshot(f"Unreadable store record {path.name}: {exc}")
        if isinstance(data, dict) and data.get("id"):
            found[str(data["id"])] = path
    return found


class Snapshot:
    """One disposable copy of the store at the pinned base."""

    def __init__(self, root: Path, install_root: Path, scope: dict[str, list[str]]) -> None:
        """Index the copied store; ``scope`` names the allowed parents, components and prefixes."""
        self.root, self._install_root, self._scope = root, install_root, scope
        self._paths = _records(root)
        self.occupied_ids = set(self._paths)

    def _breach(self, filename: str, data: dict, draft_ids: set[str]) -> str | None:
        """The first scope rule one draft breaks, or None."""
        ac_id = str(data.get("id", ""))
        parents = data.get("depends_on") or []
        rules = (
            (not _AC_ID.fullmatch(ac_id) or filename != f"{ac_id}.yaml", "filename must be <id>.yaml"),
            (ac_id in self.occupied_ids, "id is already occupied in the store"),
            (not ac_id.startswith(tuple(self._scope["allowed_id_prefixes"])),
             "id is outside the allowed id prefixes"),
            (not parents or any(p not in draft_ids and p not in self._scope["allowed_parents"]
                                for p in parents), "parent is not an allowed parent"),
            (data.get("component") not in self._scope["allowed_components"],
             "component is not an allowed component"),
        )
        return next((rule for broken, rule in rules if broken), None)

    def stage(self, drafts: dict[str, str]) -> Staged:
        """Check scope, write the drafts, repair parent back-links and stage the change.

        Raises:
            ScopeBreach: Before anything is written, naming every offending id.
            SnapshotError: If the change cannot be rendered or staged.
        """
        try:
            parsed = {name: yaml.safe_load(text) for name, text in drafts.items()}
        except yaml.YAMLError as exc:
            fail_snapshot(f"A draft is not valid YAML: {exc}")
        draft_ids = {str(data.get("id")) for data in parsed.values()}
        offending = [
            {"id": str(data.get("id")), "rule": rule}
            for name, data in parsed.items()
            if (rule := self._breach(name, data, draft_ids))
        ]
        if offending:
            raise ScopeBreach(offending)
        repairs = self._write(drafts, parsed)
        git(self.root, "add", "--", STORE)
        files = git(self.root, "diff", "--cached", "--name-only").splitlines()
        return Staged(sorted(files), repairs)

    def _write(self, drafts: dict[str, str], parsed: dict[str, dict]) -> list[dict[str, str]]:
        """Write each draft beside its existing ancestor and apply the back-link repairs."""
        repairs = []
        for name, data in parsed.items():
            parent = str(data["depends_on"][0])
            existing = parent if parent in self._paths else next(
                (str(d["depends_on"][0]) for d in parsed.values() if d.get("id") == parent), "")
            if existing not in self._paths:
                fail_snapshot(f"No stored ancestor for {data['id']}")
            (self._paths[existing].parent / name).write_text(drafts[name], encoding="utf-8", newline="")
            if parent in self._paths:
                repairs.append(self._link_child(parent, str(data["id"])))
        return repairs

    def _link_child(self, parent: str, child: str) -> dict[str, str]:
        """Append ``child`` to the parent's covered_by and return the manifest entry."""
        path = self._paths[parent]
        done = run_process(
            [sys.executable, "-c", _REPAIR, str(self._install_root / "scripts" / "ac_store"),
             str(path), child], self.root)
        if done.returncode != 0:
            fail_snapshot(f"Parent repair of {parent} failed: {done.stderr.strip()[-500:]}")
        return {"record_id": parent, "file": path.relative_to(self.root).as_posix(),
                "field": "covered_by", "action": "append", "value": child}


def _add_bundled_assets(root: Path, install_root: Path) -> None:
    """Copy each installed asset the snapshot lacks; never overwrite a consumer file."""
    for asset in BUNDLED_ASSETS:
        target = root / asset
        if target.exists():
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(install_root / asset, target)
        except OSError as exc:
            fail_snapshot(f"Cannot resolve bundled asset {asset}: {exc}")


@contextmanager
def open_snapshot(
    workspace: Path, *, base: str, install_root: Path, scope: dict[str, list[str]],
) -> Iterator[Snapshot]:
    """Yield a disposable complete copy of the workspace at ``base``; removed on every exit."""
    with TemporaryDirectory(prefix="ba-snapshot-") as directory:
        root = Path(directory) / "store"
        git(Path(directory), "clone", "--quiet", "--no-checkout", "--no-hardlinks",
            str(workspace.resolve()), str(root))
        git(root, "config", "core.autocrlf", "false")
        git(root, "checkout", "--quiet", "--detach", base)
        _add_bundled_assets(root, install_root.resolve())
        yield Snapshot(root, install_root.resolve(), scope)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-22 12:00 [python-coder]: New module. A local clone (never a git worktree) keeps the
#   consumer's index and refs untouched. (#DK-700f-5)
# ====================================================================
