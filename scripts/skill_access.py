"""
MODULE: skill_access
GOAL: Say, in one place, which granted skills this build leaves out of the specialists' instructions
    because the project has no access to what the skill needs.
BUSINESS CONTEXT: KM-400g-5. The graph questions only help where the project's graph settings are found.
    A specialist told to ask without them loses a step on every task.
ARCHITECTURE: A skill states the need once, in its own SKILL.md frontmatter: ``requires_access: neo4j``.
    ``configure`` runs once per agents phase and records the skills to leave out. Two readers ask
    ``offered``: the skills table (agent_skills_declaration) and the check that granted abilities arrived
    (agent_grant_delivery). Before ``configure`` ran, everything is offered. The settings are looked up by
    knowledge/environment.py from the package folder, exactly as the question command does; no connection
    is made and only setting NAMES ever leave this module. Build-engine module under ``scripts/``; it runs
    from the package source and needs no deploy-manifest entry.
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
import re
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

_log = logging.getLogger(__name__)
_KEY = "requires_access"
_NEO4J = "neo4j"
# scripts/knowledge is another package, so the lookup code is loaded under a name of its own.
_ALIAS = "_leafcutter_graph_settings"
_STATE: dict[str, Any] = {"skills": (), "problem": None}


def reset() -> None:
    """Forget the last build's result; every skill counts as offered again."""
    _STATE.update(skills=(), problem=None)


def configure(skills_root: Path | None, package_root: Path) -> None:
    """Find the skills that need graph access and whether this project has it.

    Args:
        skills_root: The package's ``templates/skills`` folder, or None when there is none.
        package_root: The package folder, where the lookup of the settings starts.
    """
    reset()
    skills = _skills_needing_access(skills_root) if skills_root is not None else ()
    if skills:
        _STATE.update(skills=skills, problem=_access_problem(package_root))


def offered(entries: list[dict[str, str]]) -> list[dict[str, str]]:
    """Return the grants a specialist is told about in this build.

    Args:
        entries: Output of ``normalize_entries``.

    Returns:
        list[dict[str, str]]: The same entries without those whose access is missing.
    """
    if _STATE["problem"] is None:
        return entries
    return [entry for entry in entries if entry["skill_id"] not in _STATE["skills"]]


def statement() -> str:
    """Say in one line whether the specialists were given the graph questions, and when to rebuild.

    Returns:
        str: The line for the build output; empty when no skill needs access.
    """
    if not _STATE["skills"]:
        return ""
    names = ", ".join(_STATE["skills"])
    if _STATE["problem"] is None:
        return f"graph questions: offered to the specialists ({names}). Rebuild after removing the graph settings."
    return (
        f"graph questions: NOT offered to the specialists ({names}): {_STATE['problem']}. "
        "Rebuild after adding the graph settings."
    )


def _skills_needing_access(skills_root: Path) -> tuple[str, ...]:
    """Return the ids of all skills whose frontmatter asks for graph access."""
    from template_compiler import parse_frontmatter  # noqa: PLC0415 - the compiler imports this module

    found = []
    for skill_md in sorted(skills_root.glob("*/SKILL.md")):
        try:
            text = skill_md.read_text(encoding="utf-8")
        except OSError as problem:
            _log.warning("cannot read skill %s: %s", skill_md, problem)
            raise
        frontmatter = parse_frontmatter(text)[0]
        if _KEY not in frontmatter:
            continue
        need = frontmatter[_KEY]
        if need != _NEO4J:
            message = f"{skill_md}: {_KEY} is {need!r} (expected {_NEO4J})"
            raise ValueError(message)
        found.append(skill_md.parent.name)
    return tuple(found)


def _access_problem(package_root: Path) -> str | None:
    """Return why the question command would find no settings, or None when it finds all three."""
    lookup = _lookup_module(package_root)
    if lookup is None:
        return "the package has no knowledge/environment.py"
    unreadable = _Unreadable()
    logger = logging.getLogger(lookup.__name__)
    logger.addHandler(unreadable)
    try:
        lookup.resolve_neo4j(
            SimpleNamespace(
                repository_root=str(package_root),
                neo4j_uri_env="LEAFCUTTER_NEO4J_URI",
                neo4j_username_env="LEAFCUTTER_NEO4J_USERNAME",
                neo4j_password_env="LEAFCUTTER_NEO4J_PASSWORD",
            )
        )
    except ValueError as problem:
        if unreadable.seen:
            return "the .env file could not be read"
        missing = re.findall(r"NEO4J_[A-Z]+", str(problem))
        return f"not found: {', '.join(missing)}" if missing else str(problem)
    finally:
        logger.removeHandler(unreadable)
    return None


class _Unreadable(logging.Handler):
    """Notice that the lookup skipped a settings file it could not read."""

    seen = False

    def emit(self, record: logging.LogRecord) -> None:
        """Remember that something was reported.

        Args:
            record: The lookup's warning.
        """
        self.seen = True


def _lookup_module(package_root: Path) -> ModuleType | None:
    """Load the package's own settings lookup, or return None when the package lacks it."""
    folder = package_root / "knowledge"
    if not (folder / "environment.py").is_file():
        return None
    for name in [name for name in sys.modules if name.split(".")[0] == _ALIAS]:
        del sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        _ALIAS, folder / "__init__.py", submodule_search_locations=[str(folder)]
    )
    if spec is None or spec.loader is None:
        return None
    package = importlib.util.module_from_spec(spec)
    sys.modules[_ALIAS] = package
    spec.loader.exec_module(package)
    return importlib.import_module(f"{_ALIAS}.environment")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-23 20:00 [main-session]: The need is declared on the skill, not on each grant, so the registry
#   and its regeneration stay the same with and without access. (#KM-400g-5)
