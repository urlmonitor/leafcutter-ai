"""
MODULE: scripts.ci.compare_shard_fingerprints
GOAL: Fail unless every CI test shard reported the same collected test list.
BUSINESS CONTEXT: Each shard collects the suite on its own machine and runs its
    part of that list. If the lists differ, a test can run nowhere or twice
    while every shard is green.
ARCHITECTURE: Run by ci.yml's ``test`` aggregate job on the folder of records
    the shards uploaded, one JSON file each, written by
    scripts/ci/whole_module_split.py. Standard library only: that job installs
    nothing. Exit 0 when all records agree, 1 otherwise.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RECORD_TYPES = {"group": int, "splits": int, "tests": int, "sha256": str}


def read_record(path: Path) -> dict | None:
    """Return the record in *path*, or None when it is not a complete one."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"{path.name}: cannot be read: {exc}")
        return None
    if isinstance(record, dict) and all(
        isinstance(record.get(key), kind) for key, kind in RECORD_TYPES.items()
    ):
        return record
    print(f"{path.name}: is not a fingerprint record")
    return None


def numbers(groups: list[int]) -> str:
    """Return shard numbers as ``1, 2, 3``."""
    return ", ".join(str(group) for group in sorted(groups))


def lists_of(records: list[dict]) -> dict[tuple[int, str], list[int]]:
    """Group the shard numbers by the list they reported: (tests, digest)."""
    lists: dict[tuple[int, str], list[int]] = {}
    for record in records:
        lists.setdefault((record["tests"], record["sha256"]), []).append(record["group"])
    return lists


def advice(records: list[dict], unreadable: int) -> str:
    """Say which re-run can turn the check green again.

    A shard that runs again uploads its record anew, so a record that is only
    missing is mended by re-running the failed jobs. Records that are there and
    wrong come from green shards, which only a re-run of all jobs replaces.
    """
    splits = {record["splits"] for record in records}
    if unreadable or len(splits) > 1 or len(lists_of(records)) > 1:
        return (
            "Tests may have run nowhere or twice. Look for a test id that changes "
            "between machines, then re-run ALL jobs: re-running only the failed "
            "ones compares the same records again."
        )
    return "Re-run the failed jobs: a shard that runs again uploads its fingerprint."


def problems(records: list[dict]) -> list[str]:
    """Return why these records do not prove one common list; empty when they do."""
    if not records:
        return ["no fingerprint at all: no shard reported its collected list"]
    splits = sorted({record["splits"] for record in records})
    if len(splits) > 1:
        return [f"the shards disagree about the number of shards: {numbers(splits)}"]
    found: list[str] = []
    reported = {record["group"] for record in records}
    missing = [group for group in range(1, splits[0] + 1) if group not in reported]
    if missing:
        found.append(f"no fingerprint from shard(s) {numbers(missing)}")
    lists = lists_of(records)
    if len(lists) > 1:
        found.append("the shards collected different test lists:")
        for (tests, digest), groups in sorted(lists.items(), key=lambda item: len(item[1])):
            found.append(f"  shard(s) {numbers(groups)}: {tests} tests, sha256 {digest[:16]}")
    return found


def main(argv: list[str] | None = None) -> int:
    """Compare the records under the folder named by the one argument."""
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1:
        print("usage: compare_shard_fingerprints.py <folder>")
        return 1
    paths = sorted(Path(arguments[0]).rglob("*.json"))
    records = [read_record(path) for path in paths]
    complete = [record for record in records if record is not None]
    found = problems(complete)
    for line in found:
        print(line)
    if found or len(complete) != len(records):
        print(advice(complete, len(records) - len(complete)))
        return 1
    print(f"all {len(complete)} shards collected the same {complete[0]['tests']} tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# DECISION HISTORY
# ================================================================================
# - 2026-12-28 [python-coder]: Made a shard that collected another list turn the
#   pull request red. (#TICKETLESS reason=direct-user-request)
