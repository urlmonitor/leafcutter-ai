"""
MODULE: scripts/build_orchestration/_fl_type_check.py
GOAL: The type check the green check owes for TypeScript covering tests (BO-2500e-8).
BUSINESS CONTEXT: vitest runs TypeScript without checking its types, so a type error would show
    only after the pull request.
ARCHITECTURE: The nearest tsconfig.json from the test's package folder up to the root of the
    repository governs the test, as it does for editors and node tools; each such file is checked
    once, as a whole. The compiler does not follow "references" without building, so
    ``--showConfig`` names them and every referenced project is checked by itself. A project whose
    code imports a referenced project needs that one's build output; without it the compiler
    reports TS6305 and the check is not green. "composite" needs a build record on disk and is
    switched off, because the check writes no file; two options that are only allowed with it are
    switched off too. A package of which no checked project lists a file was not checked.
"""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from _fl_common import _LOG, _scan_test_root_for_covers_tags
from done_proof import _discover_project_dir, nearest_in_repository

_SECONDS = 300
_MAX_LINES = 20
_WRITE_NOTHING = ("--noEmit", "--composite", "false", "--incremental", "false",
                  "--declarationMap", "false", "--emitDeclarationOnly", "false")
_Compiler = Callable[..., subprocess.CompletedProcess]


class _NotCheckedError(Exception):
    """The compiler did not start or did not finish; the text says which."""


def _projects(ac_ids: list[str], test_root: Path) -> dict[Path, list[Path]]:
    """``{tsconfig.json: package folders}`` for the TypeScript covering tests of *ac_ids*."""
    files = {
        Path(tag["file"]).resolve()
        for tag in _scan_test_root_for_covers_tags(test_root)
        if tag["ac_id"] in ac_ids and Path(tag["file"]).suffix in (".ts", ".tsx")
    }
    found: dict[Path, list[Path]] = {}
    for package in sorted({_discover_project_dir([file]) for file in files}):
        config = nearest_in_repository(package, "tsconfig.json")
        if config is not None:
            found.setdefault(config, []).append(package)
    return found


def _said(done: subprocess.CompletedProcess, config: Path) -> list[str]:
    """What a compiler run that failed printed; never empty."""
    lines = [line for line in (done.stdout + "\n" + done.stderr).splitlines() if line.strip()]
    return lines or [f"The type check of {config} failed with exit code {done.returncode} and no message."]


def _settings(shown: subprocess.CompletedProcess) -> dict | None:
    """The settings ``--showConfig`` printed, or ``None`` when it printed none."""
    try:
        settings = json.loads(shown.stdout)
    except ValueError as exc:
        _LOG.warning("verify_green_and_coverage: the compiler showed no settings: %s", exc)
        return None
    return settings if isinstance(settings, dict) else None


def _check(tsc: _Compiler, config: Path, packages: list[Path]) -> list[str]:
    """The errors of *config* and of every project it refers to; empty only when files of each package were checked."""
    errors: list[str] = []
    checked: list[Path] = []
    configs = [config]
    for current in configs:  # grows while it is read
        shown = tsc("--showConfig", "-p", str(current))
        settings = _settings(shown)
        if settings is None:
            errors += _said(shown, current)
            continue
        if settings.get("files"):
            checked += [(current.parent / file).resolve() for file in settings["files"]]
            done = tsc(*_WRITE_NOTHING, "-p", str(current))
            errors += _said(done, current) if done.returncode else []
        for reference in settings.get("references") or []:
            target = (current.parent / reference["path"]).resolve()
            target = target / "tsconfig.json" if target.is_dir() else target
            configs += [target] if target not in configs else []
    return errors or [
        f"The type check of {config} checked nothing in {package}: neither it nor a project it refers to lists a file there."
        for package in packages if not any(file.is_relative_to(package) for file in checked)]


def _project_errors(config: Path, packages: list[Path]) -> list[str]:
    """The errors of *config*, or one line saying why the type check did not run or finish."""
    compiler = nearest_in_repository(packages[0], "node_modules/typescript/bin/tsc")
    if compiler is None:
        return [f"The type check of {config} did not run: node_modules/typescript/bin/tsc is missing in {packages[0]} "
                "and its parent folders in the repository. Install the project's JavaScript packages."]
    end = time.monotonic() + _SECONDS

    def tsc(*arguments: str) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(["node", str(compiler), *arguments], cwd=config.parent, capture_output=True,
                                  encoding="utf-8", errors="replace", timeout=max(end - time.monotonic(), 0), check=False)
        except subprocess.TimeoutExpired as exc:
            _LOG.warning("verify_green_and_coverage: %s", exc)
            raise _NotCheckedError(f"The type check of {config} did not finish within {_SECONDS} s.") from exc
        except OSError as exc:
            _LOG.warning("verify_green_and_coverage: node could not be started: %s", exc)
            raise _NotCheckedError(f"The type check of {config} did not run: node could not be started: {exc}") from exc

    try:
        return _check(tsc, config, packages)
    except _NotCheckedError as exc:
        return [str(exc)]


def type_errors(ac_ids: list[str], test_root: Path) -> list[str] | None:
    """The first 20 lines of type errors behind the TypeScript covering tests of *ac_ids*.

    Returns:
        ``[]`` only after a clean check; ``None`` when no type check is owed, because there is no
        TypeScript covering test or no tsconfig.json governs one.
    """
    projects = _projects(ac_ids, test_root)
    if not projects:
        return None
    return [line for config, packages in projects.items() for line in _project_errors(config, packages)][:_MAX_LINES]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 02:00 [python-coder]: New module, split from _fl_coverage: referenced and composite projects are checked, and compiler and tsconfig.json are found up to the root of the repository. (#fast-lane/BO-2500e-8)
# - 2026-12-29 02:10 [python-coder]: A composite project with declarationMap or emitDeclarationOnly can be green, and a package its tsconfig.json lists no file of is not green. (#fast-lane/BO-2500e-8)
# ====================================================================
