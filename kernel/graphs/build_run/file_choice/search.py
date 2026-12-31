"""
MODULE: kernel.graphs.build_run.file_choice.search
GOAL: Propose at most 40 files a requirement's work will probably change, best first, each with
    the reason it was proposed.
BUSINESS CONTEXT: DK-900b-6-i. What a later choice step does not see here it cannot choose, so
    the files really changed must be among the proposals; order matters less.
ARCHITECTURE: Five ranked lists (words, named paths, imports, sibling requirements, declared
    files) are mixed by reciprocal rank fusion. No model, no network; every tie is broken by
    path. python -m kernel.graphs.build_run.file_choice.search --workspace W --ac-id X
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
import json
import logging
import math
from pathlib import Path
import re
import sys

from kernel.graphs.build_run.file_choice.git_read import BlobReader, GitReadError, run_git
from kernel.graphs.build_run.file_choice.record import (
    UnreadableRecordError,
    declared_files,
    parse_record,
    requirement_text,
    texts,
)
from kernel.graphs.build_run.file_choice.snapshot import (
    Snapshot,
    is_proposable,
    load_snapshot,
    path_words,
    words_of,
)

logger = logging.getLogger(__name__)

LIMIT = 40
_K1, _B = 1.2, 0.75
_COMMON = 0.4
_PATH_BONUS = 1.5
_SEEDS, _MOST_NEIGHBOURS = 10, 60
_MOST_OTHER_FILES = 40
_FUSED, _FUSION_OFFSET = 200, 20

_FAMILY = re.compile(r"(.+?-\d+[a-z]+)")
_PATH_LIKE = re.compile(r"[\w.\-]+(?:/[\w.\-]+)*")


class RequirementNotFoundError(LookupError):
    """The commit holds no record with that id, or none that can be read."""


def _best_first(scores: dict[str, float]) -> list[str]:
    """The paths by falling score, equal scores by path."""
    return sorted(scores, key=lambda path: (-scores[path], path))


def by_words(text: str, snapshot: Snapshot) -> list[str]:
    """(W) BM25 over the words of the files; a word in the path adds to it."""
    documents, count = snapshot.documents, len(snapshot.documents)
    query = words_of(text)
    holding = Counter(word for document in documents.values()
                      for word in query.keys() & document.words.keys())
    weights = {
        word: (1 + math.log(times))
        * math.log(1 + (count - holding[word] + 0.5) / (holding[word] + 0.5))
        for word, times in query.items() if 0 < holding[word] <= _COMMON * count}
    scores: dict[str, float] = {}
    for path, document in documents.items():
        damping = _K1 * (1 - _B + _B * document.length / snapshot.average_length)
        # sorted, because the last digits of a sum depend on the order of its parts
        inside = sorted(weights.keys() & document.words.keys())
        score = sum(weights[word] * document.words[word] * (_K1 + 1)
                    / (document.words[word] + damping) for word in inside)
        score += sum(weights[word] * _PATH_BONUS
                     for word in sorted(weights.keys() & path_words(path)))
        if score:
            scores[path] = score
    return _best_first(scores)


def by_name(text: str, snapshot: Snapshot) -> list[str]:
    """(P) Files whose path, or file name when only one file has it, the text names."""
    named: dict[str, list[str]] = defaultdict(list)
    for path in snapshot.documents:
        named[path.rsplit("/", 1)[-1]].append(path)
    found: dict[str, None] = {}
    for token in _PATH_LIKE.findall(text):
        for name in (token, token.removeprefix("./").rstrip(".-")):
            holders = named.get(name, []) if "." in name else []
            if name in snapshot.documents:
                found[name] = None
            elif len(holders) == 1:
                found[holders[0]] = None
    return list(found)


def by_import(seeds: Iterable[str], snapshot: Snapshot) -> list[str]:
    """(N) Files importing or imported by the seeds; a file linked to many counts less."""
    linked = snapshot.neighbours
    scores: dict[str, float] = defaultdict(float)
    for rank, seed in enumerate(seeds):
        for path in linked.get(seed, ()):
            scores[path] += 1 / (3 + rank) / math.sqrt(1 + len(linked[path]))
    return _best_first(scores)


def _family(ac_id: str) -> str:
    """The part of an id that sibling requirements share."""
    match = _FAMILY.match(ac_id)
    return match.group(1) if match else ac_id


def _changed_with(snapshot: Snapshot, records: Sequence[str]) -> Iterator[str]:
    """Files of the earlier commits that changed one of the records and few other files."""
    log = run_git(snapshot.top, "-c", "log.showSignature=false", "log", "--format=%H", "--stdin",
                  stdin="\n".join([snapshot.commit, "--", *records]) + "\n").split()
    commits = [sha for sha in log if sha != snapshot.commit]
    if not commits:
        return
    listing = run_git(snapshot.top, "diff-tree", "--stdin", "--root", "-r", "-z",
                      "--name-only", "--format=%x01", stdin="\n".join(commits) + "\n")
    for group in listing.split("\x01"):
        others = [path for path in group.strip("\0\n").split("\0") if path not in records]
        if len(others) <= _MOST_OTHER_FILES:
            yield from others


def by_sibling(ac_id: str, snapshot: Snapshot) -> list[str]:
    """(S) Files the sibling requirements declared, were built in or were changed with."""
    records = [path for other, path in sorted(snapshot.records.items())
               if other != ac_id and _family(other) == _family(ac_id)]
    if not records:
        return []
    counts: Counter[str] = Counter()
    for path in records:
        try:
            record = parse_record(snapshot.reader.read(snapshot.blobs[path]))
        except UnreadableRecordError as exc:
            logger.warning("sibling record %s is skipped: %s", path, exc)
            continue
        built = {text.split("::")[0].strip() for text in texts(record.get("implemented_by"))}
        counts.update(built.union(declared_files(record)))
    counts.update(_changed_with(snapshot, records))
    return _best_first({path: float(times) for path, times in counts.items()})


def _fuse(lists: Sequence[tuple[str, float, list[str]]], limit: int) -> list[dict[str, str]]:
    """Mix the ranked lists; the reason names each list that held the file."""
    scores: dict[str, float] = defaultdict(float)
    reasons: dict[str, list[str]] = defaultdict(list)
    for reason, weight, paths in lists:
        for rank, path in enumerate(paths[:_FUSED]):
            scores[path] += weight / (_FUSION_OFFSET + rank)
            reasons[path].append(reason)
    return [{"path": path, "reason": "; ".join(reasons[path])}
            for path in _best_first(scores)[:limit]]


def _record_of(snapshot: Snapshot, ac_id: str) -> dict[str | None, object]:
    """The record of the requirement at the commit."""
    where = snapshot.records.get(ac_id)
    if where is None:
        message = f"there is no requirement {ac_id} at commit {snapshot.commit} in {snapshot.top}"
        raise RequirementNotFoundError(message)
    try:
        return parse_record(snapshot.reader.read(snapshot.blobs[where]))
    except UnreadableRecordError as exc:
        message = f"requirement {ac_id} cannot be read at commit {snapshot.commit}: {exc}"
        raise RequirementNotFoundError(message) from exc


def propose_at(snapshot: Snapshot, ac_id: str, limit: int = LIMIT) -> list[dict[str, str]]:
    """Propose the files for one requirement of a commit that is already read."""
    record = _record_of(snapshot, ac_id)
    text = requirement_text(record)
    words, named = by_words(text, snapshot), by_name(text, snapshot)
    seeds = dict.fromkeys([*named[:_SEEDS], *words[:_SEEDS]])

    def kept(paths: list[str]) -> list[str]:
        return [path for path in paths if path in snapshot.documents and is_proposable(path)]

    return _fuse([
        ("words of the requirement", 1.0, kept(words)),
        ("named in the requirement", 2.0, kept(named)),
        ("imports or is imported by a found file", 0.6,
         kept(by_import(seeds, snapshot))[:_MOST_NEIGHBOURS]),
        ("file of a sibling requirement", 1.5, kept(by_sibling(ac_id, snapshot))),
        ("declared in the requirement", 3.0, kept(declared_files(record))),
    ], limit)


def propose(workspace: Path | str, ac_id: str, rev: str = "HEAD",
            limit: int = LIMIT) -> list[dict[str, str]]:
    """Propose at most limit files of the commit rev for the requirement, best first."""
    with BlobReader(workspace) as reader:
        return propose_at(load_snapshot(workspace, rev, reader), ac_id, limit)


def main(argv: Sequence[str] | None = None) -> int:
    """Print the proposals as JSON; exit 2 with a message when nothing can be searched."""
    parser = argparse.ArgumentParser(description="Propose the files a requirement will change.")
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--ac-id", required=True)
    parser.add_argument("--rev", default="HEAD")
    args = parser.parse_args(argv)
    try:
        proposals = propose(args.workspace, args.ac_id, rev=args.rev)
    except (RequirementNotFoundError, GitReadError) as exc:
        sys.stderr.write(f"Nothing was searched: {exc}\n")
        return 2
    sys.stdout.write(json.dumps(proposals) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: New. Files that are never proposed leave each list before the
#   lists are mixed, so they take no rank from a file that may be proposed. (#DK-900b-6-i)
# ====================================================================
