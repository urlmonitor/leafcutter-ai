"""
MODULE: kernel.standalone_agent.families.review.wrong_version_check
GOAL: Hold a test-breaker reply to the wrong-version writer's own reading and replacement
    rules and print the findings as JSON.
BUSINESS CONTEXT: DK-700a-5 / TQ-500g-1-ix. The rules stay in the writer modules of
    scripts/build_orchestration; the installed copy is run, never the workspace's.
ARCHITECTURE: Run as its own process by validators.script_errors with the writer folder and
    the workspace; the reply arrives on standard input. Nothing is written: ``alter`` works on
    copies in memory. Messages hold names, paths and rules, never file content.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any


def _entry_error(name: str, found: list[dict[str, Any]], in_scope: list[str], root: Path) -> str:
    """Why the answer for one owed name is refused, or ''."""
    from _wvw_prepare import alter  # noqa: PLC0415  (found through sys.path)
    from _wvw_reply import answer_for  # noqa: PLC0415

    answer = answer_for(found)
    if answer.replacements:
        return alter(name, answer.replacements, root, in_scope, None)[1]
    declined = len(found) == 1 and found[0].get("status") == "could_not_prepare"
    if not declined:
        return answer.reason
    if found[0].get("replacements"):
        return "a could_not_prepare entry carries replacements"
    reason = found[0].get("reason")
    return "" if isinstance(reason, str) and reason.strip() else answer.reason


def reply_errors(payload: dict[str, Any], root: Path) -> list[str]:
    """One message per broken rule; empty when the reply is accepted."""
    from _wvw_reply import ReplyError, group_by_name, parse_reply  # noqa: PLC0415

    try:
        reply = parse_reply(json.dumps(payload["reply"]), payload["work_key"])
    except ReplyError as exc:
        return [str(exc)]
    scope = payload["in_scope"]
    groups, ignored = group_by_name(reply.entries, list(scope))
    errors = [f"'{name}' is not one of the named wrong versions" for name in ignored]
    for name, found in groups.items():
        if not found and name in payload["optional"]:
            continue
        error = _entry_error(name, found, scope[name], root)
        if error:
            errors.append(f"{name}: {error}")
    return errors


def main(argv: list[str]) -> int:
    """Print ``{"errors": [...]}`` for the reply on standard input."""
    writer, workspace = argv
    sys.path.insert(0, writer)
    errors = reply_errors(json.load(sys.stdin), Path(workspace))
    sys.stdout.write(json.dumps({"errors": errors}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: New module. (#DK-700a-5)
# ====================================================================
