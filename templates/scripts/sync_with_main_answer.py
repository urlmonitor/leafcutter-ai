#!/usr/bin/env python3
"""
MODULE: sync_with_main_answer
GOAL: Read the catch-up step's one JSON answer (text on stdin, or the file named by --reply-file
    PATH, removed once read) and print ONE decision object
    on stdout: {decision, reason, reason_code, payload}, with decision one of continue,
    hand_off_resolver, hand_off_check or stop.
BUSINESS CONTEXT: FIN-100h: a malformed reply once defaulted to "already up to date". This
    reader never lets a reply it does not recognise reach continue or a hand-off: anything
    empty, not JSON, more than one object, off-vocabulary or breaking a continue invariant
    maps to stop with a reason starting "unrecognised answer" that names the failing part.
ARCHITECTURE: Stdlib only. The vocabulary (statuses, answer_version, code families, caller
    actions) is read from config/sync_step.json through sync_step_config, the same file the
    step reads. Every check returns a problem string (None when fine) instead of raising.
    Exit code is 0 whenever a decision was printed.

DECISION HISTORY:
  - 2026-12-21 [python-coder/BO-4500d-1-ii]: Created.
  - 2026-12-22 08:00 [python-coder]: Added --reply-file PATH (read once, then removed) because a JS route cannot pipe the step's output; a bad file or argument stops with "unrecognised answer". (#BO-4500d/BO-4500d-6)
"""

from __future__ import annotations

import json
import os
import re
import sys

import sync_step_config as cfg

_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_UNRECOGNISED = "unrecognised answer"


def _is_sha(value: object) -> bool:
    """True for a 40-hex object id string."""
    return isinstance(value, str) and bool(_HEX40.match(value))


def _parse(text: str) -> tuple[dict | None, str | None]:
    """(answer, None) for exactly one JSON object in *text*, else (None, what is wrong)."""
    body = text.lstrip()
    if not body:
        return None, "empty reply (no output at all)"
    try:
        value, end = json.JSONDecoder().raw_decode(body)
    except ValueError as exc:
        return None, f"reply is not JSON ({exc})"
    if body[end:].strip():
        return None, "more than one object or extra output after the first JSON object"
    if not isinstance(value, dict):
        return None, "reply is not a single JSON object"
    return value, None


def _code_problem(config: dict, answer: dict) -> str | None:
    """A non-success answer carries a configured reason_code of its status's family and a reason."""
    code = answer.get("reason_code")
    if code not in cfg.allowed_codes(config, answer["status"]):
        return f"reason_code {code!r} is not a configured code of status {answer['status']}"
    if not isinstance(answer.get("reason"), str) or not answer["reason"]:
        return "reason must be a non-empty string on a non-success answer"
    return None


def _audit_problem(answer: dict) -> str | None:
    """The invariants an up_to_date or merged answer must keep before a caller may continue."""
    audit = answer.get("audit")
    if not isinstance(audit, dict):
        return "audit is missing, so nothing proves the result was compared"
    if not _is_sha(answer.get("judged_against")):
        return "judged_against must be a 40-hex id"
    if audit.get("compared_against") != answer["judged_against"]:
        return "audit.compared_against differs from judged_against"
    if answer.get("deleted_shared_content"):
        return "deleted_shared_content must be empty on a success answer"
    count = audit.get("files_differing")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        return "audit.files_differing must be an integer of at least 0"
    trees = (audit.get("result_tree"), audit.get("shared_tree"))
    if not all(_is_sha(tree) for tree in trees):
        return "audit tree ids must be 40-hex"
    if count == 0 and trees[0] != trees[1]:
        return "audit.files_differing is 0 while the two tree ids differ"
    return None


def _success_problem(answer: dict) -> str | None:
    """Problems specific to up_to_date and merged answers."""
    if answer.get("reason_code") is not None:
        return "reason_code must be null on a success answer"
    if answer["status"] == "merged" and not _is_sha(answer.get("merge_sha")):
        return "merge_sha must be a 40-hex id on a merged answer"
    return _audit_problem(answer)


def problem_with(config: dict, answer: dict) -> str | None:
    """What is wrong with *answer* against the contract, or None when it is well formed."""
    status = answer.get("status")
    if status not in config["statuses"]:
        return f"status {status!r} is not one of {', '.join(config['statuses'])}"
    if answer.get("answer_version") != config["answer_version"]:
        return f"answer_version {answer.get('answer_version')!r} is not {config['answer_version']}"
    if status in config["success_statuses"]:
        return _success_problem(answer)
    found = _code_problem(config, answer)
    if found is None and status == "conflict":
        files = answer.get("conflicted_files")
        if not (isinstance(files, list) and files):
            return "conflicted_files must be a non-empty list on a conflict answer"
    return found


def _payload(answer: dict, action: str) -> dict:
    """The payload a decision carries, by action and status."""
    if action == "hand_off_resolver":
        return {key: answer.get(key) for key in ("conflicted_files", "base_branch", "head_branch")}
    if action == "hand_off_check":
        return {key: answer.get(key) for key in ("hook_name", "failing_files", "hook_output")}
    if answer["status"] == "conflict":
        return {"conflicted_files": answer["conflicted_files"]}
    if answer["status"] == "deletions_found":
        return {"deleted_shared_content": answer.get("deleted_shared_content"), "own_deletions": answer.get("own_deletions")}
    return {}


def decide(config: dict, answer: dict) -> dict:
    """Map a validated answer to its one decision."""
    if answer["status"] in config["success_statuses"]:
        payload = {key: answer.get(key) for key in ("judged_against", "merge_sha", "check_sources_changed")}
        return {"decision": "continue", "reason": None, "reason_code": None, "payload": payload}
    action = cfg.caller_action(config, answer["reason_code"])
    return {"decision": action, "reason": answer["reason"], "reason_code": answer["reason_code"],
            "payload": _payload(answer, action)}


def _stop(reason: str, code: str) -> dict:
    """A stop decision for a reply that cannot be trusted."""
    return {"decision": "stop", "reason": f"{_UNRECOGNISED}: {reason}", "reason_code": code, "payload": {}}


def read(text: str) -> dict:
    """Decision for the reply *text*; never continue or hand off unless the reply is recognised."""
    try:
        config = cfg.load()
    except cfg.ConfigError as exc:
        return _stop(f"the vocabulary could not be read ({exc})", "step_config_unreadable")
    answer, problem = _parse(text)
    if answer is not None:
        problem = problem_with(config, answer)
    if problem is not None or answer is None:
        return _stop(problem or "reply could not be read", "unrecognised_answer")
    return decide(config, answer)


def _read_source(argv: list[str]) -> tuple[str, str | None]:
    """(reply text, problem): stdin with no argument, or the file named by --reply-file PATH."""
    if not argv:
        try:
            return sys.stdin.read(), None
        except (OSError, UnicodeDecodeError) as exc:
            print(f"[sync_with_main_answer] stdin could not be read: {exc}", file=sys.stderr)
            return "", None
    if len(argv) != 2 or argv[0] != "--reply-file":
        return "", f"arguments {argv!r} are not --reply-file PATH"
    try:
        with open(argv[1], encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"[sync_with_main_answer] reply file could not be read: {exc}", file=sys.stderr)
        return "", f"reply file {argv[1]!r} could not be read ({exc})"
    try:
        os.remove(argv[1])  # NO STALE ANSWER: a reply is read once, never by a later call
    except OSError as exc:
        print(f"[sync_with_main_answer] reply file could not be removed: {exc}", file=sys.stderr)
    return text, None  # an empty file reads as an empty reply, which read() stops on


def main(argv: list[str] | None = None) -> int:
    """Read stdin (or --reply-file PATH), print one decision, exit 0."""
    text, problem = _read_source(sys.argv[1:] if argv is None else argv)
    decision = _stop(problem, "unrecognised_answer") if problem else read(text)
    sys.stdout.write(json.dumps(decision) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
