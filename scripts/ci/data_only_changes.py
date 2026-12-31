#!/usr/bin/env python3
"""
MODULE: data_only_changes
GOAL: Tell CI whether a pull request is DATA-ONLY (acceptance criteria,
    product-truth records, known issues, changelogs, tickets) or touches code,
    and name the small set of tests a data-only pull request must still pass.
BUSINESS CONTEXT: A pull request that changed one known-issues markdown file
    waited 28 minutes, 26 of them in the eight pytest shards. AC, product-truth
    and KI edits are frequent and small, and the shards prove nothing about
    them that the store validators and a handful of real-store tests do not.
    Data-only pull requests now skip the shards and run those tests instead
    (user decision, BrainCandy, 2026-12-22). A push to main still runs the
    whole suite, so main keeps its full check after every merge.
ARCHITECTURE: One module, invoked by two jobs of .github/workflows/ci.yml.
    ``classify`` (job ``changes``) is stdlib-only and writes ``code``, ``ac``
    and ``selftest`` to $GITHUB_OUTPUT. ``selftest`` is true when the pull
    request changes this machinery (selftest_paths): then data-guards runs on
    a code pull request too, beside the shards, so a broken guard list is
    caught by the change that broke it rather than by the next data-only
    pull request. ``guard-tests`` (job ``data-guards``) prints one pytest
    node per line: the fixed real-store guards from data_only_changes.json plus
    every test file whose ``# covers:`` tag names an AC this pull request
    changed (the AC-enforcement plugin reads work_status, so such a test's
    outcome can move with a pure data edit).

    The classification fails CLOSED: anything that is not a listed data path,
    an empty diff, a diff git could not produce, or any event other than
    pull_request is reported as code, so the full suite runs. The diff is taken
    with --no-renames so a file moved out of a code folder still counts as code.

Usage::

    python -m scripts.ci.data_only_changes classify --event pull_request \\
        --base origin/main [--github-output "$GITHUB_OUTPUT"]
    python -m scripts.ci.data_only_changes guard-tests --base origin/main

Exit codes:
    0 -- classified, or guard tests listed.
    2 -- the config file could not be read, or $GITHUB_OUTPUT could not be
         written (bad usage is argparse's 2 too). The job then fails, every
         dependent job is skipped, and the required aggregator turns red.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

logger = logging.getLogger("data_only_changes")

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = Path(__file__).with_name("data_only_changes.json")
TEST_ROOTS = ("tests", "unit_tests")
_AC_SUFFIXES = (".yaml", ".yml")
_ID_LINE = re.compile(r"^id:\s*[\"']?([A-Za-z0-9_.-]+)", re.MULTILINE)


class ConfigError(Exception):
    """The data-only config file is missing or malformed."""

    @classmethod
    def unreadable(cls, path: Path, exc: Exception) -> ConfigError:
        """The file could not be read or parsed."""
        return cls(f"cannot read {path}: {exc}")

    @classmethod
    def missing_key(cls, path: Path, key: str) -> ConfigError:
        """The file lacks a required key."""
        return cls(f"{path} has no {key!r} key")


@dataclass
class Classification:
    """The verdict for one pull request: code? ACs? the data-guard machinery itself?"""

    code: bool
    ac: bool
    reasons: list[str] = field(default_factory=list)
    selftest: bool = False


def load_config(path: Path = CONFIG_PATH) -> dict:
    """Read data_only_changes.json; raise ConfigError when it is unusable."""
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError.unreadable(path, exc) from exc
    for key in ("data_roots", "data_files", "data_suffixes", "ac_store_root", "selftest_paths", "guard_tests"):
        if key not in config:
            raise ConfigError.missing_key(path, key)
    return config


def is_data_path(path: str, config: dict) -> bool:
    """True when *path* is a listed data file or under a data root, and carries a data suffix."""
    pure = PurePosixPath(path)
    suffix = pure.suffix or pure.name
    if suffix not in config["data_suffixes"]:
        return False
    if path in config["data_files"]:
        return True
    return any(path.startswith(root) for root in config["data_roots"])


def classify(changed: list[str] | None, config: dict) -> Classification:
    """Classify a pull request's changed files; fail closed to code."""
    if not changed:
        return Classification(True, False, ["no changed files could be read: treated as code"])
    code_files = [path for path in changed if not is_data_path(path, config)]
    ac = any(path.startswith(config["ac_store_root"]) for path in changed)
    selftest = any(path in config["selftest_paths"] for path in changed)
    if code_files:
        shown = code_files[:20]
        more = len(code_files) - len(shown)
        reasons = [f"code file: {path}" for path in shown]
        if more:
            reasons.append(f"... and {more} more code file(s)")
        return Classification(True, ac, reasons, selftest)
    return Classification(False, ac, [f"all {len(changed)} changed file(s) are data"])


def changed_files(base: str, repo: Path = REPO_ROOT) -> list[str] | None:
    """Return the files changed between *base*'s merge base and HEAD, or None on git failure."""
    cmd = ["git", "-C", str(repo), "diff", "--name-only", "--no-renames", f"{base}...HEAD"]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        stderr = getattr(exc, "stderr", "") or ""
        logger.warning("git diff against %s failed (%s): %s", base, exc, stderr.strip())
        return None
    return [line for line in result.stdout.splitlines() if line.strip()]


def _ac_id_of(path: str, base: str, repo: Path) -> str:
    """The ``id:`` of a changed AC record, read at HEAD, else at *base*, else its file stem."""
    on_disk = repo / path
    text = ""
    if on_disk.is_file():
        text = on_disk.read_text(encoding="utf-8", errors="replace")
    else:
        cmd = ["git", "-C", str(repo), "show", f"{base}:{path}"]
        try:
            shown = subprocess.run(cmd, capture_output=True, text=True, check=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            logger.warning("cannot read %s at %s (%s): using its file name as the id", path, base, exc)
        else:
            text = shown.stdout
    match = _ID_LINE.search(text)
    return match.group(1) if match else PurePosixPath(path).stem


def changed_ac_ids(changed: list[str], config: dict, base: str, repo: Path = REPO_ROOT) -> set[str]:
    """Every AC id whose record file this pull request added, modified or deleted."""
    root = config["ac_store_root"]
    return {
        _ac_id_of(path, base, repo)
        for path in changed
        if path.startswith(root) and path.endswith(_AC_SUFFIXES)
    }


def covering_test_files(ac_ids: set[str], repo: Path = REPO_ROOT) -> list[str]:
    """Test files under tests/ and unit_tests/ whose covers tag names any of *ac_ids*."""
    if not ac_ids:
        return []
    from scripts.ac_store.test_enforcement import COVERS_TAG_RE, covers_ids_from_match

    hits: list[str] = []
    for test_root in TEST_ROOTS:
        for test_file in sorted((repo / test_root).rglob("test_*.py")):
            text = test_file.read_text(encoding="utf-8", errors="replace")
            named = {tag for m in COVERS_TAG_RE.finditer(text) for tag in covers_ids_from_match(text, m)}
            if named & ac_ids:
                hits.append(test_file.relative_to(repo).as_posix())
    return hits


def guard_nodes(config: dict, covering: list[str]) -> list[str]:
    """The fixed guard nodes plus *covering*, without running any file twice."""
    covering_set = set(covering)
    fixed = [entry["node"] for entry in config["guard_tests"]]
    kept = [node for node in fixed if node.split("::", 1)[0] not in covering_set]
    return kept + [path for path in covering if path not in kept]


def _write_outputs(verdict: Classification, github_output: str | None) -> bool:
    """Print the verdict and append it to $GITHUB_OUTPUT; False when that write failed."""
    flags = (("code", verdict.code), ("ac", verdict.ac), ("selftest", verdict.selftest))
    lines = [f"{name}={'true' if value else 'false'}" for name, value in flags]
    for reason in verdict.reasons:
        print(reason)
    print("\n".join(lines))
    if not github_output:
        return True
    try:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    except OSError:
        logger.exception("cannot write %s", github_output)
        return False
    return True


def _cmd_classify(args: argparse.Namespace, config: dict) -> int:
    """`classify`: write code/ac/selftest for this event; 2 when the outputs could not be written."""
    if args.event != "pull_request":
        verdict = Classification(True, True, [f"event {args.event}: the whole suite runs"], False)
    else:
        verdict = classify(changed_files(args.base), config)
    return 0 if _write_outputs(verdict, args.github_output) else 2


def _cmd_guard_tests(args: argparse.Namespace, config: dict) -> int:
    """`guard-tests`: print the pytest nodes a data-only pull request must pass."""
    changed = changed_files(args.base) or []
    ac_ids = changed_ac_ids(changed, config, args.base)
    covering = covering_test_files(ac_ids)
    print(f"changed AC ids: {sorted(ac_ids) or 'none'}; covering test files: {len(covering)}", file=sys.stderr)
    for node in guard_nodes(config, covering):
        print(node)
    return 0


def _parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[2].strip())
    sub = parser.add_subparsers(dest="command", required=True)
    cls = sub.add_parser("classify", help="decide code vs data-only")
    cls.add_argument("--event", required=True, help="github.event_name")
    cls.add_argument("--base", default="origin/main", help="base ref of the pull request")
    cls.add_argument("--github-output", default=None, help="path of $GITHUB_OUTPUT")
    guard = sub.add_parser("guard-tests", help="list the data-guard pytest nodes")
    guard.add_argument("--base", default="origin/main", help="base ref of the pull request")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point (logging is configured by the __main__ guard, never on import or in tests)."""
    args = _parser().parse_args(argv)
    try:
        config = load_config()
    except ConfigError:
        logger.exception("data-only config unusable")
        return 2
    if args.command == "classify":
        return _cmd_classify(args, config)
    return _cmd_guard_tests(args, config)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    sys.exit(main())


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-22 [claude/ci-data-only-fast-path]: Created. Data-only pull
#   requests (AC, product-truth records, KI, changelogs, tickets) skip the
#   eight pytest shards and run fixed real-store guard tests plus the tests
#   covering each changed AC; fails closed to code on any doubt.
#   (#TICKETLESS reason=user-requested-ci-speedup-direct-pr)
# - 2026-12-22 [claude/ci-data-only-widen-paths]: Added exact data_files
#   (docs/INDEX.md, docs/product-truth/index.json) and the ADR folder as a
#   data root. The first AC PR on the new CI (#1553) was classed as code
#   only because of those files riding along.
#   (#TICKETLESS reason=user-requested-ci-speedup-direct-pr)
