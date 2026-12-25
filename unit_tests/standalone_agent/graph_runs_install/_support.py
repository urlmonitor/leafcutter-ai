"""
MODULE: unit_tests.standalone_agent.graph_runs_install._support
GOAL: Shared helpers of the DK-900g-1 tests: one real install, one scratch package copy,
    build runs, and reading what the graph-run phase declares.
BUSINESS CONTEXT: An adopting project gets everything the graph runs need, or the build says
    what is missing.
ARCHITECTURE: The install is built once per session into "plant shop". Failure cases mutate
    one package copy per module (git-listed files only) and restore it afterwards. No file
    count or full file list is fixed here: other work adds carried files.
"""

from __future__ import annotations

import contextlib
import importlib
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PHASE_MODULE = ROOT / "scripts" / "build_phases_graph_runs.py"
GRAPH_REQUIREMENTS = "templates/bin/requirements-standalone-graph.txt"
# The run modules DK-900g-1 names. One is checked only once its source file exists:
# run_usage (DK-900c) and the channel proof (BO-4600b-1) are not built yet.
NAMED_RUN_FILES = (
    "kernel/graphs/runtime.py",
    "kernel/persistence/checkpointer.py",
    "kernel/persistence/run_store.py",
    "kernel/interaction/core.py",
    "kernel/interaction/channel_proof.py",
    "kernel/interaction/channel_proof_cli.py",
    "kernel/observability/run_usage.py",
    "kernel/observability/tracer.py",
)
# Printed by build.py only after every guard and deploy phase has passed.
SUCCESS_LINE = "Build version:"
# Folders build.py does not need for these cases; leaving them out keeps the copy quick.
_NOT_COPIED = ("tickets/", "reports/", "unit_tests/", "tests/", "leafcutter-web/", "changelogs/",
               "docs/acceptance-criteria/", "docs/analysis/")


def named_run_files() -> list[str]:
    """Return the named run files that exist in the source today."""
    return [name for name in NAMED_RUN_FILES if (ROOT / name).is_file()]


def declared_run_files() -> list[str]:
    """Return the named run files plus the phase's own declaration, once it exists."""
    names = set(named_run_files())
    if PHASE_MODULE.is_file():
        sys.path.insert(0, str(ROOT / "scripts"))
        names.update(importlib.import_module("build_phases_graph_runs").GRAPH_RUN_FILES)
    return sorted(names)


def require_phase_module(package: Path = ROOT) -> Path:
    """Return the graph-run phase module of a package, failing when there is none."""
    module = package / "scripts" / "build_phases_graph_runs.py"
    assert module.is_file(), "no graph-run deploy phase: scripts/build_phases_graph_runs.py"
    return module


def run_build(package: Path, target: Path) -> subprocess.CompletedProcess[str]:
    """Run the package's build.py into target as a consumer would."""
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    return subprocess.run(
        [sys.executable, str(package / "scripts" / "build.py"), "--target-dir", str(target),
         "--no-log-root"],
        cwd=package, env=env, capture_output=True, encoding="utf-8", errors="replace",
        timeout=600, check=False,
    )


def output_of(built: subprocess.CompletedProcess[str]) -> str:
    """Return both output streams of a build."""
    return built.stdout + built.stderr


def assert_refused(built: subprocess.CompletedProcess[str]) -> str:
    """Assert the build failed before it reported success; return its output."""
    text = output_of(built)
    assert built.returncode != 0, "the build succeeded; it should have been refused"
    assert SUCCESS_LINE not in text, "the build reported success before it failed"
    return text


def normalised(text: str) -> str:
    """Fold package spellings the PEP 503 way."""
    return re.sub(r"[-_.]+", "-", text.lower())


def pins(text: str) -> dict[str, str]:
    """Return the exact '==' pins of a requirements text by normalised name."""
    found = re.findall(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*([^\s#;]+)", text, re.M)
    return {normalised(name): version for name, version in found}


def install_python(install: Path, code: str) -> subprocess.CompletedProcess[str]:
    """Run code in a fresh isolated interpreter that sees the install root first."""
    preamble = f"import sys; sys.path.insert(0, {str(install)!r}); "
    return subprocess.run(
        [sys.executable, "-I", "-B", "-c", preamble + code], cwd=install, capture_output=True,
        encoding="utf-8", errors="replace", timeout=120, check=False,
    )


def copy_package(destination: Path) -> Path:
    """Copy the tracked and new, not ignored, package files build.py can read."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, capture_output=True, encoding="utf-8", check=True, timeout=120,
    ).stdout.split("\0")
    for relative in listed:
        source = ROOT / relative
        if not relative or relative.startswith(_NOT_COPIED) or not source.is_file():
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return destination


@contextlib.contextmanager
def restored(*paths: Path) -> Iterator[None]:
    """Let a test change or delete files of the package copy, then put them back."""
    saved = {path: path.read_bytes() if path.is_file() else None for path in paths}
    try:
        yield
    finally:
        for path, content in saved.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(content)


# DECISION HISTORY
# 2026-12-25 [DK-900g-1] One install and one package copy shared by the graph-run tests.
