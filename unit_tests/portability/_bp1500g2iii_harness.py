"""
MODULE: unit_tests/portability/_bp1500g2iii_harness.py
GOAL: Shared setup for AC BP-1500g-2-iii -- one package copy, one initial
    copy-layout build, a "v2" edit of that copy's templates, and per-scenario
    snapshots of the built project.
AC: docs/acceptance-criteria/build_pipeline/BP-1500-honest-builds/BP-1500g-2-iii.yaml
ARCHITECTURE: A sibling of `_bp1500g1_harness` / `_bp1500g2_harness`; the real
    build runners and the collision-line regex are imported from there. The
    shared built project is cached with functools.lru_cache so every test file
    of this AC reuses one initial build.
"""

from __future__ import annotations

import atexit
import functools
import json
import os
import shutil
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from _bp1500g1_harness import run_build, temporary_package_skill_template  # noqa: E402
from _bp1500g2_harness import _COLLISION_LINE_RE  # noqa: E402

FAMILIES = ("agents", "skills", "commands", "hooks", "workflows")
# Workflow scripts have no mirror; commands mirror under .gemini/workflows.
MIRRORS = {"agents": "agents", "skills": "skills", "commands": "workflows", "hooks": "hooks"}
NOTICE_PREFIX = "[build] NOTICE: a local change is being replaced:"
BUILD_TIMEOUT = 280
_STRATEGY_VAR = "LEAFCUTTER_SHIM_STRATEGY"
_SOURCE_DIRS = {
    "agents": ("agents",),
    "skills": ("skills",),
    "commands": ("commands", "workflows"),
    "hooks": ("hooks",),
    "workflows": ("workflows-js",),
}
_V2_MARKERS = {".md": "<!-- {} -->", ".py": "# {}", ".js": "// {}"}
V2_TAG = "bp1500g2iii-package-v2"
ADDED_FILE = "bp1500g2iii_added_by_v2.md"


class Item(NamedTuple):
    """One shipped item; *rel* is the file edited, relative to its family."""

    family: str
    rel: str

    @property
    def name(self) -> str:
        return self.rel.split("/")[0] if self.family == "skills" else Path(self.rel).stem

    @property
    def installed(self) -> str:
        return f".claude/{self.family}/{self.rel}"

    @property
    def output(self) -> str:
        return f".leafcutter/{self.family}/{self.rel}"

    @property
    def mirror(self) -> str | None:
        folder = MIRRORS.get(self.family)
        return None if folder is None else f".gemini/{folder}/{self.rel}"


SKILL = Item("skills", "ac-audit/SKILL.md")
AGENT = Item("agents", "ac-triage.md")
AGENT_COMMIT = Item("agents", "commit.md")
COMMAND = Item("commands", "build-backlog.md")
COMMAND_COMMIT = Item("commands", "commit.md")
HOOK = Item("hooks", "check_exception_handling_hook.py")
WORKFLOW = Item("workflows", "build-ticket.js")
ONE_PER_FAMILY = (SKILL, AGENT, COMMAND, HOOK, WORKFLOW)
ALL_EDITED = (SKILL, AGENT, AGENT_COMMIT, COMMAND, COMMAND_COMMIT, HOOK, WORKFLOW)


class Shared(NamedTuple):
    build_script: Path
    project: Path
    changed: dict[str, Item]
    names: dict[str, set[str]]


def _tmp(prefix: str) -> Path:
    path = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
    atexit.register(shutil.rmtree, path, True)
    return path


@contextmanager
def shim_env(strategy: str | None) -> Iterator[None]:
    """Set (or, for None, unset) LEAFCUTTER_SHIM_STRATEGY for one build."""
    previous = os.environ.pop(_STRATEGY_VAR, None)
    if strategy is not None:
        os.environ[_STRATEGY_VAR] = strategy
    try:
        yield
    finally:
        os.environ.pop(_STRATEGY_VAR, None)
        if previous is not None:
            os.environ[_STRATEGY_VAR] = previous


def build(shared: Shared, target: Path, *args: str, strategy: str | None = "copy") -> str:
    """One real build of *target* with the package copy; returns stdout+stderr."""
    with shim_env(strategy):
        result = run_build(
            target, *args, timeout=BUILD_TIMEOUT, build_script=shared.build_script
        )
    out = result.stdout + "\n" + result.stderr
    assert result.returncode == 0, f"build {args} exited {result.returncode}:\n{out}"
    return out


def _append(path: Path, line: str) -> bytes:
    content = path.read_bytes() + f"\n{line}\n".encode()
    path.write_bytes(content)
    return content


def edit(target: Path, item: Item) -> bytes:
    """The adopter edits *item* in place; returns the bytes they left."""
    marker = _V2_MARKERS[Path(item.rel).suffix].format(
        f"adopter-edit {item.family}/{item.name}"
    )
    return _append(target / item.installed, marker)


def _names_in(project: Path, family: str) -> set[str]:
    return {
        p.name if family == "skills" else p.stem
        for p in (project / ".claude" / family).iterdir()
        if p.name != "__pycache__"
    }


def _pick_and_change(package: Path, project: Path, family: str, taken: set[str]) -> Item:
    """Change, in the package copy, one item of *family* the adopter never edits."""
    for name in sorted(_names_in(project, family) - taken):
        file_name = {"skills": f"{name}/SKILL.md", "hooks": f"{name}.py",
                     "workflows": f"{name}.js"}.get(family, f"{name}.md")
        item = Item(family, file_name)
        if not (project / item.installed).is_file():
            continue
        if item.mirror and not (project / item.mirror).is_file():
            continue
        for source_dir in _SOURCE_DIRS[family]:
            source = package / "templates" / source_dir / file_name
            if source.is_file():
                _append(source, _V2_MARKERS[source.suffix].format(V2_TAG))
                if family == "skills":
                    (source.parent / ADDED_FILE).write_text(f"{V2_TAG}\n", encoding="utf-8")
                return item
    raise AssertionError(f"premise broken: no changeable {family} item found")


@functools.lru_cache(maxsize=None)
def shared_project() -> Shared:
    """One initial copy-layout build, then package v2 pending in the copy."""
    with temporary_package_skill_template() as planted:
        build_script = planted.build_script
    package = build_script.parents[1]
    project = _tmp("bp1500g2iii-base-") / "adopter_project"
    (project / ".claude").mkdir(parents=True)
    (project / ".claude" / "skills_config.json").write_text(
        json.dumps({"workflows": {"enabled": True}}), encoding="utf-8"
    )
    build(Shared(build_script, project, {}, {}), project)

    for family in FAMILIES:
        folder = project / ".claude" / family
        assert folder.is_dir() and not folder.is_symlink(), f"not a copy: {folder}"
    for item in ALL_EDITED:
        assert (project / item.installed).is_file(), f"missing: {item.installed}"

    names = {family: _names_in(project, family) for family in FAMILIES}
    # README is documentation, not an item, and the scripts/ folders ship files of
    # that name too, whose own collision lines would be mistaken for it.
    taken = {item.name for item in ALL_EDITED} | {"README"}
    # A name shared between families is never picked as a changed item.
    for family in FAMILIES:
        for other in FAMILIES:
            if other != family:
                taken |= names[family] & names[other]
    changed = {f: _pick_and_change(package, project, f, taken) for f in FAMILIES}

    audit = package / "templates" / "skills" / "ac-audit"
    _append(audit / "scripts" / "audit_ac_area.py", f"# {V2_TAG}")
    (audit / ADDED_FILE).write_text(f"{V2_TAG}\n", encoding="utf-8")
    return Shared(build_script, project, changed, names)


def clone(shared: Shared) -> Path:
    """A private copy of the built project for one scenario."""
    target = _tmp("bp1500g2iii-case-") / "adopter_project"
    shutil.copytree(shared.project, target, symlinks=True)
    return target


def state(target: Path) -> dict[str, bytes]:
    """Every installed, mirrored and output-root family file, by relative path."""
    roots = [".claude", ".gemini", *(f".leafcutter/{f}" for f in FAMILIES)]
    return {
        path.relative_to(target).as_posix(): path.read_bytes()
        for root in roots
        for path in (target / root).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


def folder(files: dict[str, bytes], prefix: str) -> dict[str, bytes]:
    return {k: v for k, v in files.items() if k.startswith(prefix + "/")}


def assert_v2_reached_output(shared: Shared, files: dict[str, bytes]) -> None:
    """Premise: the changed templates really produced a new package version."""
    for item in shared.changed.values():
        assert V2_TAG.encode() in files[item.output], f"premise: no v2 in {item.output}"
    skill = shared.changed["skills"].name
    for name in (skill, SKILL.name):
        assert f".leafcutter/skills/{name}/{ADDED_FILE}" in files, f"premise: {name}"


def _token_names(shared: Shared, token: str, item: Item) -> bool:
    segments = [s for s in token.replace("\\", "/").split("/") if s]
    if not segments or item.name not in (segments[-1], Path(segments[-1]).stem):
        return False
    families = [s for s in segments[:-1] if s in FAMILIES]
    if any(f != item.family for f in families):
        return False
    shared_name = any(
        item.name in found for family, found in shared.names.items() if family != item.family
    )
    return bool(families) or item.family == "skills" or not shared_name


def collision_lines(output: str) -> list[tuple[str, str]]:
    return [(m.group("name"), m.group("winner").lower()) for m in _COLLISION_LINE_RE.finditer(output)]


def lines_for(shared: Shared, output: str, item: Item) -> list[tuple[str, str]]:
    return [(t, w) for t, w in collision_lines(output) if _token_names(shared, t, item)]


def assert_named_once(shared: Shared, output: str, items: tuple[Item, ...]) -> None:
    """Exactly one 'adopter' line per item of *items*, and no other line."""
    lines = collision_lines(output)
    wrong = {
        f"{i.family}/{i.name}": lines_for(shared, output, i)
        for i in items
        if [w for _, w in lines_for(shared, output, i)] != ["adopter"]
    }
    assert not wrong, f"not named exactly once with winner adopter: {wrong}\nall lines: {lines}"
    assert len(lines) == len(items), f"expected {len(items)} collision lines, got: {lines}"


def assert_current_version(files: dict[str, bytes], item: Item) -> None:
    assert files.get(item.installed) == files[item.output], (
        f"{item.installed} was not updated to the package's current version"
    )
    if item.family == "skills":
        root = f"skills/{item.name}"
        expected = folder(files, f".leafcutter/{root}")
        for key, content in expected.items():
            installed = key.replace(".leafcutter/", ".claude/", 1)
            assert files.get(installed) == content, f"{installed} was not updated"
