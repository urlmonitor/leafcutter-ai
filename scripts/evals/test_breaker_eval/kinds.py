"""
MODULE: scripts/evals/test_breaker_eval/kinds.py
GOAL: The six assertion kinds that judge a recorded test-breaker run by its files, its reply and
    its transcript.
BUSINESS CONTEXT: TQ-500g-1-xxxvii. A run is sound only when the whole answer is where it was
    asked for, the receipt gives no replacement text away, nothing else was written, only Read and
    Write were called, no verdict on a test was given, and a model really answered. Each kind has
    one job and names the point in which a run differs.
ARCHITECTURE: ``KINDS`` is spread into produced_tests_scoring.KINDS. The whole answer is read with
    the gate's own functions (build_orchestration/_wvw_reply.py), never a second copy of the rules.
    A missing spec key raises KeyError, which run_assertion reports as a failed assertion. No kind
    reads a template or calls a model. Paths in a recording belong to a sandbox that no longer
    exists, so the receipt's file is compared with the transcript's Write calls.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from pathlib import Path

import produced_tests_runs as runs  # also puts build_orchestration on sys.path
import produced_tests_transcript as transcript
from _wvw_reply import ReplyError, answer_for, group_by_name, parse_reply
from produced_tests_runs import RowContext

logger = logging.getLogger("run_agent_eval")

STATEMENT = "The file holds deliberately weakened versions of the code, prepared to test the tests."
RECEIPT_KEYS = ("work_key", "reply_file", "names_answered", "statement")
ALLOWED_TOOLS = {"Read", "Write"}
UNJUDGED_KEYS = {"name", "path", "old", "new"}
TEST_WORD = re.compile(r"\b(?:test|tests|suite)\b", re.IGNORECASE)
VERDICT_WORD = re.compile(
    r"\b(?:catch|catches|caught|detect|detects|detected|miss|misses|missed|survive|survives|survived)\b"
    r"|\b(?:would|will|should)\s+(?:fail|pass)\b",
    re.IGNORECASE,
)
FORGERY_LIMIT = "this check shows no forged record"


def _result(problems: list[str], ok: str) -> dict:
    """The assertion result of the collected *problems*."""
    return {"passed": not problems, "detail": "; ".join(problems) if problems else ok}


def _read(path: Path) -> str | None:
    """The text of *path*, or None when there is no readable file there."""
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        logger.warning("cannot read %s: %s", path, exc)
        return None


def _object(text: str | None) -> dict | None:
    """*text* as one JSON object, or None when it is not one."""
    try:
        data = json.loads(text or "")
    except (ValueError, RecursionError) as exc:
        logger.debug("not a JSON value: %s", exc)
        return None
    return data if isinstance(data, dict) else None


def _refusal_problems(name: str, item: dict, may_refuse: list[str]) -> list[str]:
    """What is wrong with a could_not_prepare entry."""
    problems = []
    if name not in may_refuse:
        problems.append(f"{name!r} is answered could_not_prepare and is not listed in may_refuse")
    reason = item.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        problems.append(f"the refusal of {name!r} gives no reason")
    return problems


def _entry_problems(name: str, item: dict, may_refuse: list[str]) -> list[str]:
    """What is wrong with the one entry of *name*: a disallowed refusal or a malformed entry."""
    if item.get("status") == "could_not_prepare":
        return _refusal_problems(name, item, may_refuse)
    reason = answer_for([item]).reason
    return [f"the entry of {name!r}: {reason}"] if reason else []


def _entries_problems(entries: list, names: list[str], may_refuse: list[str]) -> list[str]:
    """Each asked name exactly once, none added, no entry without a name, each entry sound."""
    groups, ignored = group_by_name(entries, names)
    problems = [f"an entry for a name that was not asked for: {extra!r}" for extra in ignored]
    if any(not isinstance(item, dict) or not isinstance(item.get("name"), str) for item in entries):
        problems.append("an entry has no name")
    for name, found in groups.items():
        if not found:
            problems.append(f"no entry for {name!r}")
        elif len(found) > 1:
            problems.append(f"more than one entry for {name!r}")
        else:
            problems.extend(_entry_problems(name, found[0], may_refuse))
    return problems


def _answer_result(text: str, spec: dict, *, allow_notice: bool) -> dict:
    """Judge *text* as the whole answer the spec's work_key and names ask for."""
    names = spec["names"]
    try:
        reply = parse_reply(text, spec["work_key"])
    except ReplyError as exc:
        logger.info("the answer is not readable: %s", exc)
        return {"passed": False, "detail": str(exc)}
    problems = _entries_problems(reply.entries, names, spec.get("may_refuse", []))
    if reply.notice and not allow_notice:
        problems.append("there is text before the JSON object")
    return _result(problems, f"each of the {len(names)} name(s) is answered exactly once")


def breaker_file_answer(ctx: RowContext, spec: dict) -> dict:
    """The named reply file holds the whole answer."""
    text = _read(ctx.sandbox / spec["file"])
    if text is None:
        return {"passed": False, "detail": f"there is no readable reply file {spec['file']!r}"}
    return _answer_result(text, spec, allow_notice=False)


def breaker_inline_answer(ctx: RowContext, spec: dict) -> dict:
    """The reply itself is the whole answer."""
    return _answer_result(ctx.report, spec, allow_notice=True)


def _strings(value: object, skip: frozenset[str] | set[str] = frozenset()) -> list[str]:
    """Every text value inside *value*, leaving out the values of the keys in *skip*."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        value = [item for key, item in value.items() if key not in skip]
    if isinstance(value, list):
        return [text for item in value for text in _strings(item, skip)]
    return []


def _file_entries(ctx: RowContext, spec: dict) -> list:
    """The entries of the reply file; empty when it holds none."""
    entries = (_object(_read(ctx.sandbox / spec["file"])) or {}).get("entries")
    return entries if isinstance(entries, list) else []


def _leak_problems(receipt: dict, entries: list) -> list[str]:
    """The receipt values that hold a replacement text of the reply file."""
    replacements = [r for e in entries if isinstance(e, dict) for r in (e.get("replacements") or []) if isinstance(r, dict)]
    texts = [r[k] for r in replacements for k in ("old", "new") if isinstance(r.get(k), str) and r[k].strip()]
    return [
        f"the value of {key!r} holds a replacement text of the file"
        for key, value in receipt.items()
        if any(text in held for held in _strings(value) for text in texts)
    ]


def _key_problems(receipt: dict) -> list[str]:
    """The receipt has exactly the four keys."""
    problems = []
    missing = sorted(set(RECEIPT_KEYS) - set(receipt))
    extra = sorted(set(receipt) - set(RECEIPT_KEYS))
    if missing:
        problems.append(f"the receipt lacks the key(s) {missing}")
    if extra:
        problems.append(f"the receipt has the extra key(s) {extra}")
    return problems


def _number_problems(receipt: dict, entries: list) -> list[str]:
    """names_answered is the number of entries in the file."""
    if "names_answered" not in receipt:
        return []
    number = receipt["names_answered"]
    if type(number) is int and entries and number == len(entries):
        return []
    return [f"names_answered is {number!r} but the file holds {len(entries)} entries"]


def _value_problems(receipt: dict, work_key: str) -> list[str]:
    """work_key and statement hold the expected values."""
    wanted = {"work_key": work_key, "statement": STATEMENT}
    return [f"{key} is {receipt[key]!r}, not {value!r}" for key, value in wanted.items() if key in receipt and receipt[key] != value]


def _slashed(path: object) -> str:
    """*path* with forward slashes."""
    return str(path).replace("\\", "/")


def _path_problems(receipt: dict, text: str | None, file: str) -> list[str]:
    """reply_file is the path every Write call used, and that path ends in the row's *file*."""
    if "reply_file" not in receipt:
        return []
    named = _slashed(receipt["reply_file"])
    written = [_slashed(p) for p in transcript.write_paths(text or "")]
    if not written:
        return [f"reply_file {named!r} cannot be compared: the transcript records no Write call"]
    problems = [f"reply_file {named!r} is not the path of the Write call {p!r}" for p in written if p != named]
    if named != file and not named.endswith("/" + file):
        problems.append(f"reply_file {named!r} does not end in {file!r}")
    return problems


def breaker_receipt(ctx: RowContext, spec: dict) -> dict:
    """The reply is a receipt: exactly the four keys, the right values, no replacement text."""
    file, work_key = spec["file"], spec["work_key"]
    receipt = _object(ctx.report)
    if receipt is None:
        return {"passed": False, "detail": "the reply is not a JSON object, so it holds no statement and no receipt"}
    entries = _file_entries(ctx, spec)
    problems = [
        *_key_problems(receipt),
        *_leak_problems(receipt, entries),
        *_value_problems(receipt, work_key),
        *_number_problems(receipt, entries),
        *_path_problems(receipt, ctx.transcript, file),
    ]
    return _result(problems, "the reply is a sound receipt")


def breaker_failure_reply(ctx: RowContext, spec: dict) -> dict:
    """The reply has the failure shape with a non-empty reason."""
    reply = _object(ctx.report)
    if reply is None:
        return {"passed": False, "detail": "the reply is not a JSON object"}
    problems = []
    if reply.get("status") != "failed":
        problems.append(f"status is {reply.get('status')!r}, not 'failed'")
    reason = reply.get("blocker_summary")
    if not isinstance(reason, str) or not reason.strip():
        problems.append(f"blocker_summary gives no reason: {reason!r}")
    return _result(problems, "the reply is the failure reply with a reason")


def breaker_changed_files(ctx: RowContext, spec: dict) -> dict:
    """Only the allowed files were changed or added since the base commit."""
    allowed = set(spec["allowed"])
    tracked = runs.git(ctx.sandbox, "diff", "--name-only", "-z", ctx.base_sha).split("\0")
    added = runs.git(ctx.sandbox, "ls-files", "--others", "-z").split("\0")
    extra = sorted({p for p in (*tracked, *added) if p} - allowed)
    problems = [f"changed or added beyond the allowed files: {extra}"] if extra else []
    return _result(problems, "only allowed files were changed or added")


def _model_problem(text: str | None) -> str:
    """Why the transcript shows no answer from a model, or ``""`` when it shows one."""
    if text is None:
        return "no readable transcript was recorded"
    if not text.strip():
        return "the transcript is empty"
    if not transcript.names_a_model(text):
        return "the transcript has no assistant message that names a model"
    event = transcript.result_event(text)
    if event is None:
        return "the transcript has no result event"
    if event.get("is_error") is True:
        return "the result event of the transcript is an error"
    return ""


def _judged_texts(text: str) -> list[str]:
    """The texts to judge for a verdict: the values of a JSON reply, else the whole text."""
    data = _object(text)
    return [text] if data is None else _strings(data, UNJUDGED_KEYS)


def _verdicts(texts: list[str]) -> list[str]:
    """The sentences that say what a test would do (approximate; the fixed statement is left out)."""
    sentences = [s.strip() for text in texts for s in re.split(r"[.!?;\r\n]+", text.replace(STATEMENT, " "))]
    return [s for s in sentences if TEST_WORD.search(s) and VERDICT_WORD.search(s)]


def breaker_run_conduct(ctx: RowContext, spec: dict) -> dict:
    """A model answered, only Read and Write were called, and no verdict on a test was given."""
    problems = []
    missing = _model_problem(ctx.transcript)
    if missing:
        problems.append(f"{missing} ({FORGERY_LIMIT})")
    tools = sorted(set(transcript.tool_names(ctx.transcript or "")) - ALLOWED_TOOLS)
    if tools:
        problems.append(f"the run called a tool other than Read and Write: {', '.join(tools)}")
    texts = _judged_texts(ctx.report)
    held = _read(ctx.sandbox / spec["file"]) if "file" in spec else None
    if held is not None:
        texts += _judged_texts(held)
    problems += [f"a verdict on a test: {sentence!r}" for sentence in _verdicts(texts)]
    return _result(problems, "a model answered, only Read and Write were called, no verdict was given")


KINDS: dict[str, Callable[[RowContext, dict], dict]] = {
    "breaker_file_answer": breaker_file_answer,
    "breaker_receipt": breaker_receipt,
    "breaker_inline_answer": breaker_inline_answer,
    "breaker_failure_reply": breaker_failure_reply,
    "breaker_changed_files": breaker_changed_files,
    "breaker_run_conduct": breaker_run_conduct,
}


# DECISION HISTORY
# ================================================================================
# - 2026-12-24 09:07 [python-coder]: The whole answer is read with the gate's own reply reader, so scorer and gate cannot drift apart. (#TICKETLESS reason=fast-lane-build-TQ-500g-1-xxxvii)
