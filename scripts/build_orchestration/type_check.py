# criterion: DK-900b-1-xx
"""
MODULE: scripts/build_orchestration/type_check.py
GOAL: Judge the uncommitted Python files of a build by the type check the project's pull requests
    have to pass.
BUSINESS CONTEXT: DK-900b-1-xx. A build run opened pull requests whose type check was red, because
    nothing in the run looked at types.
ARCHITECTURE: No rule stands here. The project's own scripts/ci/mypy_ratchet.py decides what is new
    and words each finding; the files in scope and the base branch are read out of the project's
    ci.yml by its scripts/run_ci_local.py. ``--root <workspace> --limit-seconds N --files F ...``
    prints one JSON object ``{outcome, detail, findings}``. ok, nothing_to_inspect and refused are
    verdicts. not_available: the project has no such check, an older one, or this Python has no
    mypy. could_not_check: the check is there and gave no verdict. Exit 0 for ok, nothing_to_inspect
    and not_available, else 1.
    A file Python cannot parse is refused without mypy, which would give no error list for it.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import sys
import traceback
from pathlib import Path
from types import ModuleType
from typing import Any

_LOG = logging.getLogger("type_check")
RATCHET = "scripts/ci/mypy_ratchet.py"
CI_READER = "scripts/run_ci_local.py"
WORKFLOW = ".github/workflows/ci.yml"
BASE_BRANCH = "main"
LIMIT_SECONDS = 600


class NotAvailableError(Exception):
    """The project has no type check this script can run."""

    @classmethod
    def because(cls, reason: str) -> NotAvailableError:
        return cls(reason)


def _answer(outcome: str, detail: str, findings: list[str] | None = None) -> dict[str, Any]:
    return {"outcome": outcome, "detail": detail, "findings": findings or []}


def _require_check(root: Path) -> None:
    """Refuse a project whose pull requests are not checked this way, or a Python without mypy."""
    workflow = root / WORKFLOW
    if not (root / RATCHET).is_file() or not (root / CI_READER).is_file():
        raise NotAvailableError.because(f"this project has no {RATCHET}")
    if not workflow.is_file() or RATCHET not in workflow.read_text(encoding="utf-8"):
        raise NotAvailableError.because(f"{WORKFLOW} of this project does not run {RATCHET}")
    if importlib.util.find_spec("mypy") is None:
        raise NotAvailableError.because(f"mypy is not installed in {sys.executable}")


def _load(root: Path, relative: str) -> ModuleType:
    """The project's own module of this path."""
    name = f"_type_check_{Path(relative).stem}"
    spec = importlib.util.spec_from_file_location(name, root / relative)
    if spec is None or spec.loader is None:
        raise NotAvailableError.because(f"{relative} cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # its dataclasses look themselves up
    spec.loader.exec_module(module)
    return module


def _syntax_errors(root: Path, paths: list[str]) -> list[str]:
    """One finding per file Python cannot parse."""
    found = []
    for path in paths:
        try:
            compile((root / path).read_bytes(), path, "exec", dont_inherit=True)
        except (SyntaxError, ValueError) as exc:
            _LOG.info("%s cannot be parsed: %s", path, exc)
            line = getattr(exc, "lineno", None) or 1
            found.append(f"{path}:{line}: new error [syntax] {getattr(exc, 'msg', exc)}")
    return found


def _findings(ratchet: ModuleType, errors: Any, increases: list[Any]) -> list[str]:
    """Each new error and each added ignore in the words of the check, one text each."""
    rows = [row for error in errors.new for row in ratchet.render_new_error(error)]
    found = ["\n".join(pair) for pair in zip(rows[::2], rows[1::2], strict=True)]
    for increase in increases:
        line = (increase.added_lines or (1,))[0]
        what, remedy = ratchet.render_ignore_increase(increase)
        found.append(f"{increase.path}:{line}: {what.removeprefix(f'{increase.path}: ')}\n{remedy}")
    return found


def check(root: Path, files: list[str], seconds: int) -> dict[str, Any]:
    """The verdict on these files as they lie in the workspace."""
    _require_check(root)
    ratchet = _load(root, RATCHET)
    if not hasattr(ratchet, "compare_changes"):
        raise NotAvailableError.because(
            f"{RATCHET} of this project is older than the build run and judges committed files only")
    command = _load(root, CI_READER).typecheck_command(root, BASE_BRANCH)
    base = command[command.index("--base") + 1]
    merge_base = ratchet.resolve_merge_base(root, base)
    changes = ratchet.working_tree_changes(
        root, merge_base, files, command[command.index("--") + 1:])
    if not changes:
        return _answer("nothing_to_inspect", "none of these files is in the scope of the check")
    broken = _syntax_errors(root, [change.head_path for change in changes])
    if broken:
        return _answer("refused", "a file cannot be parsed", broken)
    errors, increases = ratchet.compare_changes(
        root, merge_base, changes, only_new=True, seconds=seconds)
    found = _findings(ratchet, errors, increases)
    return _answer("refused" if found else "ok", f"{len(changes)} files judged", found)


def main(argv: list[str] | None = None) -> int:
    """Print the verdict; every failure of the check itself is could_not_check."""
    parser = argparse.ArgumentParser(description="Type check of uncommitted files.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--limit-seconds", type=int, default=LIMIT_SECONDS)
    parser.add_argument("--files", nargs="+", required=True)
    args = parser.parse_args(argv)
    sys.dont_write_bytecode = True  # the project's scripts are loaded from its workspace
    try:
        answer = check(args.root.resolve(), args.files, args.limit_seconds)
    except NotAvailableError as exc:
        _LOG.info("types are not checked: %s", exc)
        answer = _answer("not_available", str(exc))
    except Exception as exc:  # noqa: BLE001 - project code runs here; nothing may look like a pass
        _LOG.warning("the type check gave no verdict:\n%s", traceback.format_exc())
        answer = _answer("could_not_check", f"{type(exc).__name__}: {exc}")
    print(json.dumps(answer, ensure_ascii=False))
    return int(answer["outcome"] in ("refused", "could_not_check"))


if __name__ == "__main__":
    sys.exit(main())


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: New script. (#DK-900b-1-xx)
# ====================================================================
