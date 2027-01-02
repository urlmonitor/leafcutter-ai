"""
MODULE: kernel.graphs.build_run.existing_test_runs
GOAL: Run the existing tests that use the code a build run changed, and say which ones broke.
BUSINESS CONTEXT: DK-900b-1-xii. A green gate only knows the tests of the run's own requirement;
    a change may break a test somewhere else. The pull request names those tests. What the check
    shows never stops the run and calls no model.
ARCHITECTURE: The snapshot of HEAD, which does not hold the run's own tests, gives who imports
    whom (file_choice.snapshot); using() walks the importers, ranked() puts the tests that name
    what the change took away first, and the install script existing_tests.py runs them. Tests
    beside a broken one get one second call. An answer is kept per draft in the run's work
    folder, so the same draft is not tested twice.
"""

# criterion: DK-900b-1-xii
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
import json
import logging
import math
from pathlib import Path, PurePosixPath
from typing import Any

from kernel.contracts.base import sha256_hex
from kernel.graphs.build_run import scripts
from kernel.graphs.build_run.file_choice import git_read, snapshot
from kernel.graphs.build_run.request import StageStop
from kernel.graphs.build_run.state import GREEN_GATE, RunEnv
from kernel.graphs.workspace_steps.tree import digest, git_result, read_bytes, write_bytes

logger = logging.getLogger(__name__)

#: How many product files may lie between a test and a changed file.
STEPS = 2
#: The limits of the first and the second call for one draft, and of all drafts of a run.
FIRST_SECONDS, SECOND_SECONDS, ALL_SECONDS = 600, 300, 1800
_NAMED = 20
_HEAD = "Existing tests that use the changed code: "


def _is_test(path: str) -> bool:
    """Whether the file holds tests itself, unlike a helper beside them."""
    name = PurePosixPath(path).name
    if name.endswith(".py"):
        return name.startswith("test_") or name.endswith("_test.py")
    return ".test." in name


def using(
    importers: Mapping[str, set[str]], changed: Sequence[str], steps: int,
) -> dict[str, int]:
    """Each test that uses a changed file, with the number of product files in between.

    A test, and a helper in a test folder, is passed through and is no step.
    """
    found: dict[str, int] = {}
    level, distance = set(changed), 0
    seen = set(level)
    while level and distance <= steps:
        further: set[str] = set()
        waiting = sorted(level)
        while waiting:
            for path in sorted(importers.get(waiting.pop(), set()) - seen):
                if not (snapshot.is_test_side(path) or _is_test(path)):
                    further.add(path)
                    continue
                seen.add(path)
                waiting.append(path)
                if _is_test(path):
                    found[path] = distance
        level, distance = further - seen, distance + 1
        seen |= level
    return found


def ranked(
    snap: snapshot.Snapshot, found: Mapping[str, int], lines: Sequence[str],
) -> list[str]:
    """The tests in the order to run: shared rare words first, then nearer, then by path."""
    spread = Counter(word for document in snap.documents.values() for word in document.words)
    words = [word for word in snapshot.words_of("\n".join(lines)) if spread[word]]
    weight = {word: math.log(len(snap.documents) / spread[word]) for word in words}

    def key(path: str) -> tuple[float, int, str]:
        shared = sum(weight[word] for word in words if word in snap.documents[path].words)
        return -shared, found[path], path

    return sorted(found, key=key)


def beside(
    importers: Mapping[str, set[str]], broken: Sequence[str], left: Sequence[str],
) -> list[str]:
    """The tests not run yet that share a helper with a broken one.

    First those of the helper of whose tests the largest share broke, else in the order given.
    """
    files = {name.partition("::")[0] for name in broken}
    share: dict[str, float] = {}
    for helper, users in importers.items():
        if (not files & users or not snapshot.is_test_side(helper) or _is_test(helper)
                or PurePosixPath(helper).name == "__init__.py"):
            continue
        tests = {path for path in users if _is_test(path)}
        for path in tests:
            share[path] = max(share.get(path, 0.0), len(files & tests) / len(tests))
    return sorted((path for path in left if path in share), key=lambda path: -share[path])


def _changed_lines(root: Path, changed: Sequence[str]) -> list[str]:
    """The lines the change takes away, or the new ones when it only adds."""
    done = git_result(root, "diff", "--no-ext-diff", "-U0", "HEAD", "--", *changed)
    rows = [row for row in done.stdout.splitlines() if not row.startswith(("--- ", "+++ "))]
    gone = [row[1:] for row in rows if row.startswith("-")]
    return gone or [row[1:] for row in rows if row.startswith("+")]


def _call(env: RunEnv, root: Path, names: Sequence[str], limit: int) -> dict[str, Any]:
    """Run these test files with the install's script and return its answer."""
    done = scripts.call(env, GREEN_GATE, scripts.EXISTING_TESTS,
                        ["--test-root", str(root), "--limit-seconds", str(limit)], cwd=root,
                        stdin=json.dumps(list(names)))
    return scripts.answer_of(GREEN_GATE, scripts.EXISTING_TESTS, done)


def _joined(
    first: dict[str, Any], second: Mapping[str, Any], sent: Sequence[str],
) -> dict[str, Any]:
    """The first answer with that of the second call; what gave no result stays not run."""
    if "error" in second:
        logger.warning("the second run of existing tests gave no result: %s", second["error"])
        return first
    joined = dict(first)
    for key in ("failing_tests", "failed_before", "skipped", "errors"):
        kept = list(first.get(key) or [])
        joined[key] = kept + [item for item in second.get(key) or [] if item not in kept]
    joined["seconds"] = first.get("seconds", 0) + second.get("seconds", 0)
    still = set(second.get("not_run", sent))
    joined["not_run"] = [name for name in first.get("not_run") or []
                         if name not in sent or name in still]
    return joined


def _with_neighbours(
    env: RunEnv, root: Path, importers: Mapping[str, set[str]], first: dict[str, Any],
) -> dict[str, Any]:
    """The first answer, with the call for the tests beside a broken one added."""
    more = beside(importers, first.get("failing_tests") or [], first.get("not_run") or [])
    if not more:
        return first
    try:
        second = _call(env, root, more, SECOND_SECONDS)
    except StageStop as exc:  # what the first call found must not be lost
        logger.warning("run %s: the second run of existing tests did not run: %s",
                       env.run_id, exc)
        return first
    return _joined(first, second, more)


def _look(env: RunEnv, root: Path, changed: Sequence[str]) -> dict[str, Any]:
    """Find, order and run the tests that use the changed files."""
    with git_read.BlobReader(root) as reader:
        snap = snapshot.load_snapshot(root, "HEAD", reader)
    found = using(snap.importers, changed, STEPS)
    if not found:
        return {"files": 0}
    order = ranked(snap, found, _changed_lines(root, changed))
    first = _call(env, root, order, FIRST_SECONDS)
    return _with_neighbours(env, root, snap.importers, first)


def _kept(path: Path) -> dict[str, Any] | None:
    """A kept answer; None when there is none or it cannot be read."""
    data = read_bytes(path)
    if data is None:
        return None
    try:
        return dict(json.loads(data))
    except (ValueError, TypeError) as exc:
        logger.warning("the kept answer %s is unreadable: %s", path, exc)
        return None


def observe(env: RunEnv, root: Path, changed: Sequence[str]) -> dict[str, Any]:
    """What the existing tests that use the changed files show; a failure never stops the run."""
    if not changed:
        return {"files": 0}
    content = "|".join(f"{name}:{digest(read_bytes(root / name))}" for name in sorted(changed))
    path = env.work(f"existing-tests-{sha256_hex(content)[:16]}.json")
    kept = _kept(path)
    if kept is not None:
        return kept
    spent = sum((_kept(other) or {}).get("seconds", 0)
                for other in path.parent.glob("existing-tests-*.json"))
    if spent >= ALL_SECONDS:
        return {"error": "the time a run has for them was used up by earlier drafts"}
    try:
        answer = _look(env, root, changed)
    except (StageStop, git_read.GitReadError) as exc:
        logger.warning("run %s: the existing tests were not run: %s", env.run_id, exc)
        return {"error": str(exc)}
    write_bytes(path, json.dumps(answer).encode("utf-8"))
    return answer


def _quoted(text: str) -> str:
    """An error text on one line, as code, so that nothing in it is read as markdown."""
    return "`" + " ".join(text.split())[:300].replace("`", "'") + "`"


def in_words(answer: Mapping[str, Any]) -> list[str]:
    """The lines of the pull request about the existing tests."""
    if answer.get("error"):
        return [f"{_HEAD}not run, {' '.join(str(answer['error']).split())}"]
    if not answer.get("files"):
        return [f"{_HEAD}none found."]
    broken = answer.get("failing_tests") or []
    lines = [f"{_HEAD}{answer['files']} files, {len(broken)} tests fail since this change, "
             f"{len(answer.get('failed_before') or [])} failed already before it."]
    reasons = {found["nodeid"]: f": {_quoted(str(found.get('error') or ''))}"
               for found in answer.get("errors") or []}
    for title, names in (("Fails since this change", broken),
                         ("Not run", answer.get("not_run") or []),
                         ("Cannot run on this machine", answer.get("skipped") or [])):
        lines += [f"- {title}: {name}{reasons.get(name, '')}" for name in names[:_NAMED]]
        if len(names) > _NAMED:
            lines.append(f"- {title}: {len(names) - _NAMED} more")
    return lines


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: A build run runs the existing tests that use its changed code
#   and names the broken ones; it never stops for them. (#DK-900b-1-xii)
# ====================================================================
