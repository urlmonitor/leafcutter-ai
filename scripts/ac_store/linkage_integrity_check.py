"""
MODULE: linkage_integrity_check
GOAL: Pre-pytest linkage-integrity check that flags dangling ``# covers:`` tags.
BUSINESS CONTEXT: A test tagged with an AC id absent from the AC store is
    enforced (fail-safe), but the dangling reference is a defect in its own
    right: the tag is a typo or points at a deleted AC.  This check turns the
    set of unresolved tags emitted by the pytest enforcement plugin
    (TQ-100b-1-ii) into a loud, non-zero failure that names each offender.
ARCHITECTURE: Reads ``{test_id, covers_tag}`` records either straight from the
    test tree with the done-proof tag reader (``--test-root``; what a pre-pytest
    run uses, since no pytest session has run yet) or from a JSON file (as
    produced by ``scripts.ac_store.pytest_ac_enforcement.unresolved_tag_records``),
    and re-resolves every tag against the AC store via
    :func:`scripts.ac_store.test_enforcement.build_ac_work_status_cache`
    (one read per invocation).  Exit 1 on a real violation; exit 0 when the
    set is clean.  An internal error (unreadable records file) is logged to
    stderr and fails open (exit 0) so it is never mistaken for a violation.

Usage:
    python -m scripts.ac_store.linkage_integrity_check --test-root T --ac-store-root S
    python -m scripts.ac_store.linkage_integrity_check --records F --ac-store-root S

This check also owns two further violation classes (TQ-100c-2-i / -ii), both
only evaluated with ``--test-root``: a done AC with zero covering tests, and a
done -> not-done downgrade (from git history) while a covering test fails.
Zero coverage applies only to done leaf (L2/L3) code/schema ACs; ``--baseline``
lists tolerated shrink-only debt (TQ-100c-3).
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections import Counter
from pathlib import Path

from scripts.ac_store import _linkage_downgrade, _linkage_scope, test_enforcement


_TYPO_TAG_RE = re.compile(r"^[A-Z]{2,6}(?:-[A-Z]{2,6})?-[a-z]")


def find_dangling(records: list[dict], cache: dict[str, str]) -> list[dict]:
    """Return the records whose ``covers_tag`` resolves to no AC in *cache*.

    Args:
        records: ``{test_id, covers_tag}`` dicts.
        cache: AC id -> work_status mapping from the AC store.

    Returns:
        The subset of *records* whose tag is absent from *cache*.
    """
    return [r for r in records if r.get("covers_tag") not in cache]


def find_zero_coverage(
    records: list[dict], cache: dict[str, str], scope: dict[str, dict] | None = None
) -> list[str]:
    """Return the ids of done ACs that no record's ``covers_tag`` names (TQ-100c-2-i).

    When *scope* (from ``_linkage_scope.load_ac_scope``) is given, only done leaf
    code ACs are returned (TQ-100c-3).

    Args:
        records: ``{test_id, covers_tag}`` dicts read from the whole test tree.
        cache: AC id -> work_status mapping from the AC store.
        scope: Optional per-AC metadata restricting which ACs are in scope.

    Returns:
        Sorted ids of ACs whose work_status is done and which have zero covering tests.
    """
    covered = {r.get("covers_tag") for r in records}
    return sorted(
        ac for ac, status in cache.items()
        if status == "done" and ac not in covered
        and (scope is None or _linkage_scope.in_zero_coverage_scope(scope.get(ac)))
    )


def records_from_test_root(test_root: Path) -> list[dict]:
    """Return a ``{test_id, covers_tag}`` record per covers tag under *test_root*.

    Uses the done-proof tag reader, so the check and done-proof agree on what a
    tag is (tag position only; covers text inside a string literal is not a tag).

    Args:
        test_root: Root directory of the test tree.

    Returns:
        One record per tag; ``test_id`` is ``<file:line>::<function>`` and ``function``
        carries the test's classes in front (``TestA::test_x``) where they are certain.
    """
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    from _done_proof_tag_scan import _scan_test_root_report  # noqa: PLC0415

    tags, malformed, _unscannable = _scan_test_root_report(Path(test_root))
    records = [
        {
            "test_id": f"{tag['location']}::{tag.get('function')}",
            "covers_tag": tag["ac_id"],
            "file": str(tag.get("file", "")),
            "function": name,
        }
        for tag, name in zip(tags, _names_with_classes(tags), strict=True)
    ]
    records.extend(_typo_records(malformed))
    return records


class _ClassTests(ast.NodeVisitor):
    """Collects which class test each line of a test file belongs to, in :attr:`owner`.

    A line belongs to the innermost ``test_*`` function around it or, in the comment block
    right above one, to that function.  Its name is ``""`` when pytest cannot be sure to
    run exactly that function under its classes: a class inside a block or function.
    """

    def __init__(self, lines: list[str]) -> None:
        self.owner: dict[int, str] = {}
        self.bound: Counter[str] = Counter()
        self.bases: set[str] = set()
        self._lines = lines
        self._scope: list[str] = []
        self._certain = True

    def _bind(self, name: str) -> None:
        self.bound["::".join([*self._scope, name])] += 1

    def _inside(self, node: ast.AST, name: str, certain: bool) -> None:
        before = self._certain
        self._scope.append(name)
        self._certain = certain
        super().generic_visit(node)
        self._scope.pop()
        self._certain = before

    def generic_visit(self, node: ast.AST) -> None:
        """Visit any other node; what a block holds may not exist or exist twice."""
        before = self._certain
        self._certain = before and isinstance(node, ast.Module)
        super().generic_visit(node)
        self._certain = before

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Note the class and its bases, then visit its body."""
        self._bind(node.name)
        self.bases.update(ast.unparse(base).rpartition(".")[2] for base in node.bases)
        self._inside(node, node.name, self._certain)

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        """Give a test its lines, the comment block above included, then visit its body."""
        self._bind(node.name)
        if node.name.startswith("test_"):
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            while first > 1 and self._lines[first - 2].lstrip().startswith("#"):
                first -= 1
            name = "::".join([*self._scope, node.name]) if self._certain and self._scope else ""
            self.owner.update(dict.fromkeys(range(first, (node.end_lineno or first) + 1), name))
        self._inside(node, node.name, False)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Name(self, node: ast.Name) -> None:
        """Note an assignment, which may replace a class or test."""
        if isinstance(node.ctx, ast.Store):
            self._bind(node.id)

    def visit_alias(self, node: ast.alias) -> None:
        """Note an import, which may replace a class."""
        self._bind(node.asname or node.name)

    def certain_name(self, line: int) -> str:
        """Return the ``TestA::test_x`` of *line*, ``""`` when another function may answer to it.

        That is so when a part of the name is bound twice, or when another class inherits
        the test: it may fail there while it passes here.
        """
        parts = self.owner.get(line, "").split("::")
        once = all(self.bound["::".join(parts[:n])] == 1 for n in range(1, len(parts) + 1))
        return "::".join(parts) if once and self.bases.isdisjoint(parts) else ""


def _class_tests(file: Path) -> _ClassTests:
    """Return the class tests of *file*; none for one that cannot be read or is not Python."""
    try:
        text = file.read_text(encoding="utf-8") if file.suffix == ".py" else ""
        tree = ast.parse(text)
    except (OSError, SyntaxError, ValueError) as exc:
        print(f"WARNING: linkage_integrity_check: cannot read the classes of {file}: {exc}", file=sys.stderr)
        text, tree = "", ast.Module(body=[], type_ignores=[])
    tests = _ClassTests(text.split("\n"))
    tests.visit(tree)
    return tests


def _names_with_classes(tags: list[dict]) -> list[str]:
    """Return for each tag its test's name, with the enclosing classes in front where that is certain.

    The tag reader gives the bare name, by which pytest finds no test inside a class, and
    gives a tag above a class or decorator to the test before it.  The classes are added
    only when the tag stands in, or in the comment block right above, a test of that name
    that nothing else in the file can answer for.  Otherwise the name stays bare: pytest
    does not find it and the test counts as failing.
    """
    files: dict[Path, _ClassTests] = {}
    names: list[str] = []
    for tag in tags:
        file, bare = Path(tag["file"]), str(tag.get("function", ""))
        if file not in files:
            files[file] = _class_tests(file)
        line = str(tag["location"]).rpartition(":")[2]
        name = files[file].certain_name(int(line) if line.isdigit() else 0)
        names.append(name if name.rpartition("::")[2] == bare else bare)
    return names


def _typo_records(malformed: list[dict]) -> list[dict]:
    """Return records for malformed tags that look like a mistyped AC id.

    A value shaped ``PREFIX-word`` (AC-style prefix, lowercase tail, e.g.
    ``ZZ-no-such-ac``) can only be a typo'd AC reference, so it is reported as
    dangling.  Other malformed values (``UNKNOWN``, ticket names) stay ignored.
    """
    return [
        {
            "test_id": f"{rec.get('location')}::{rec.get('function')}",
            "covers_tag": str(rec["value"]),
            "file": str(rec.get("file", "")),
            "function": str(rec.get("function", "")),
        }
        for rec in malformed
        if _TYPO_TAG_RE.match(str(rec.get("value", "")))
    ]


def main(argv: list[str] | None = None) -> int:
    """Run the check; return the process exit status.

    Args:
        argv: Command-line arguments (defaults to ``sys.argv[1:]``).

    Returns:
        1 when at least one violation is found and ``--report-only`` is not
        set; 0 otherwise (including fail-open on an unreadable records file).
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--test-root", help="Test tree to read covers tags from (pre-pytest).")
    source.add_argument("--records", help="JSON list of {test_id, covers_tag}.")
    parser.add_argument("--ac-store-root", required=True, help="AC store root directory.")
    parser.add_argument(
        "--report-only", action="store_true",
        help="Print every violation but exit 0 (soft rollout mode).",
    )
    parser.add_argument(
        "--baseline", help="JSON {comment, ids}: shrink-only list of tolerated zero-coverage ACs.",
    )
    args = parser.parse_args(argv)

    if args.test_root:
        if not Path(args.test_root).is_dir():
            print(f"ERROR: linkage_integrity_check: no test tree at {args.test_root}", file=sys.stderr)
            return 2
        records = records_from_test_root(Path(args.test_root))
        print(f"LINKAGE-INTEGRITY: read {len(records)} covers tag(s) under {args.test_root}")
    else:
        try:
            records = json.loads(Path(args.records).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"WARNING: linkage_integrity_check: cannot read records: {exc}", file=sys.stderr)
            return 0

    cache = test_enforcement.build_ac_work_status_cache(args.ac_store_root)
    dangling = find_dangling(records, cache)
    for rec in dangling:
        print(
            f"LINKAGE-INTEGRITY: {rec.get('test_id')} covers {rec.get('covers_tag')} "
            f"which is absent from the AC store (dangling reference)."
        )
    violations = len(dangling)
    if args.test_root:
        violations += _report_tree_violations(records, cache, args)
    if violations and args.report_only:
        print(f"LINKAGE-INTEGRITY: report-only: {violations} violation(s) printed above; not failing.")
        return 0
    return 1 if violations else 0


def _report_tree_violations(records: list[dict], cache: dict[str, str], args: argparse.Namespace) -> int:
    """Print the coverage-gap and downgrade violations; return how many were found.

    Only meaningful for a full test tree (``--test-root``): a records file holds
    just the session's dangling tags, so it cannot show an AC has no tests.
    """
    scope = _linkage_scope.load_ac_scope(args.ac_store_root)
    gaps = find_zero_coverage(records, cache, scope)
    baseline = _linkage_scope.load_baseline(args.baseline) if args.baseline else set()
    covered = {str(r["covers_tag"]) for r in records if r.get("covers_tag")}
    new, tolerated, stale = _linkage_scope.split_by_baseline(gaps, baseline, covered)
    for ac_id in new:
        print(
            f"LINKAGE-INTEGRITY: AC {ac_id} is done but has zero covering tests "
            f"(coverage-gap violation: a shipped feature needs a protecting test)."
        )
    for ac_id in tolerated:
        print(f"LINKAGE-INTEGRITY: AC {ac_id} has zero covering tests (baselined coverage debt; not failing).")
    for ac_id in stale:
        print(
            f"LINKAGE-INTEGRITY: AC {ac_id} now has a covering test; remove it from "
            f"the baseline {args.baseline} (baseline is shrink-only)."
        )
    downgrades = _linkage_downgrade.find_downgrades_while_failing(
        records, cache, args.ac_store_root, Path(args.test_root)
    )
    for ac_id, status, rec in downgrades:
        print(
            f"LINKAGE-INTEGRITY: AC {ac_id} was downgraded from done to {status or 'no status'} "
            f"while its covering test {rec.get('test_id')} is failing (downgrade-while-failing)."
        )
    return len(new) + len(stale) + len(downgrades)


if __name__ == "__main__":
    sys.exit(main())
