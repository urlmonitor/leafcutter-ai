"""
MODULE: graph_ask.py
GOAL: Start the package's graph questions from any project that has the package installed.
BUSINESS CONTEXT: The question command lives inside the package folder, whose name and place differ
    per project; this script is deployed to one fixed place, so documentation can name it.
ARCHITECTURE: Standard library only, and no query logic: it finds the package and hands over to
    knowledge.ask.cli.
"""

from __future__ import annotations

import sys
from pathlib import Path

NO_ANSWER = 2


def find_package(script: Path) -> Path | None:
    """Find the folder that holds the package.

    Args:
        script: Absolute path of this script, two folders below the project folder.

    Returns:
        Path | None: The project folder itself or one of its direct subfolders; None if neither
        holds the package.
    """
    project = script.parents[2]
    folders = [project, *sorted(p for p in project.iterdir() if p.is_dir() and not p.name.startswith("."))]
    return next((folder for folder in folders if (folder / "knowledge" / "ask" / "cli.py").is_file()), None)


def main() -> int:
    """Hand the command line over to the package.

    Returns:
        int: The question command's exit code, or 2 when it could not be started.
    """
    script = Path(__file__).resolve()
    package = find_package(script)
    if package is None:
        print(
            f"No answer: the package with the graph questions (knowledge/ask) was not found in {script.parents[2]} "
            "or its direct subfolders.\nPut the package folder there, or update it to a version that has knowledge/ask.",
            file=sys.stderr,
        )
        return NO_ANSWER
    sys.path.insert(0, str(package))
    try:
        from knowledge.ask.cli import command
    except ModuleNotFoundError as problem:
        if (problem.name or "").split(".")[0] == "knowledge":
            raise
        requirements = package / "knowledge" / "requirements-neo4j.txt"
        print(
            f"No answer: the Python package '{problem.name}' is not installed for {sys.executable}.\n"
            f'Install with: "{sys.executable}" -m pip install -r "{requirements}" "pydantic>=2,<3"',
            file=sys.stderr,
        )
        return NO_ANSWER
    return command(sys.argv[1:], script.name)


if __name__ == "__main__":
    raise SystemExit(main())


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-23 12:00 [main-session]: Fixed, deployed entry point that finds the package by itself. (#KM-400g-4)
