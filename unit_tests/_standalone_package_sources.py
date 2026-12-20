"""
MODULE: _standalone_package_sources
GOAL: Include the installed specialist's source files in scratch build packages.
BUSINESS CONTEXT: DK-700e-1 adds required inputs outside the usual template trees.
ARCHITECTURE: Read the deploy phase's source list before each fixture mutates its copy.
"""
from pathlib import Path
from shutil import copy2

from scripts.build_phases_standalone_agent import _runtime_files


def copy_runtime_sources(source: Path, package: Path) -> None:
    """Supply missing package inputs without copying the graph or importing a runner."""
    for relative in _runtime_files(source):
        destination = package / relative
        if not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            copy2(source / relative, destination)


# DECISION HISTORY
# 2026-12-20 [DK-700e-1] Follow the source manifest so partial builds exercise the same installer.
