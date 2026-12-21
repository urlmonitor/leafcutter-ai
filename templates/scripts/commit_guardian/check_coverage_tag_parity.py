#!/usr/bin/env python3
"""
MODULE: check_coverage_tag_parity
GOAL: Prove the four coverage-tag recognition rules still agree, by running them
    over the same real test files and blocking when any one of them diverges.
BUSINESS CONTEXT: TQ-100b-5. The done-proof reader (test_enforcement
    COVERS_TAG_RE, plus its import-fallback copy in check_done_proof) and the
    commit-guardian readers (check_test_ac_tags COVERS_REGEX, check_ac_coverage
    _COVERS_REGEX) each spell the tag grammar themselves. A one-sided edit
    silently makes one gate see tags the other ignores; this check turns that
    drift into a block that names the capture, the file and the rules involved.
ARCHITECTURE: Standalone CLI, one JSON object on stdout. The reader modules are
    never imported (no side effects): each rule's compiled pattern is lifted
    from its source file's AST (last module-level assignment wins, so a later
    override is seen exactly as Python would see it). Sibling layout:
    ``<layout>/commit_guardian/<this file>`` and ``<layout>/ac_store/``.

    Rules: R1 test_enforcement.COVERS_TAG_RE, R1f check_done_proof fallback
    COVERS_TAG_RE, R2 check_test_ac_tags.COVERS_REGEX, R3 check_ac_coverage.
    _COVERS_REGEX; with ``--source-dir`` also R2src (the template source of R2).
    A record is every line in a test file carrying a ``# covers:`` or
    ``// covers:`` marker; a rule accepts it when its pattern matches the line.

    Patterns are read WITHOUT eval(): only ``re.compile(<string literal>[, re.FLAG
    [| re.FLAG ...]])`` is accepted, the literal read with ast.literal_eval.

    Exit status: 0 when every record gets the same verdict from every rule, 1
    on any disagreement AND (fail closed) when a rule's source file cannot be
    read or parsed, its pattern variable is absent, or its pattern is not a
    plain ``re.compile`` of a literal; the message names variable and file.
    Other unexpected errors exit 0 (fail-open hook carve-out).
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
from pathlib import Path

_MARKER_RE = re.compile(r"(?:#|//)\s*covers:\s*(\S*)")
_FUNCTION_RE = re.compile(r"^\s*(?:async\s+)?def\s+(\w+)")
_EXCLUDED_DIRS = {"node_modules", ".next", "dist", "coverage", ".git", "__pycache__", ".venv"}
_SUFFIXES = {".py", ".ts", ".tsx"}

_HERE = Path(__file__).resolve().parent
# rule -> (path relative to the layout root, pattern variable name)
_RULE_SOURCES = {
    "R1": ("ac_store/test_enforcement.py", "COVERS_TAG_RE"),
    "R1f": ("commit_guardian/check_done_proof.py", "COVERS_TAG_RE"),
    "R2": ("commit_guardian/check_test_ac_tags.py", "COVERS_REGEX"),
    "R3": ("commit_guardian/check_ac_coverage.py", "_COVERS_REGEX"),
}


class RuleLoadError(Exception):
    """A rule's pattern cannot be obtained; always blocks (never fail-open)."""


class PatternNotFoundError(RuleLoadError):
    """A rule's pattern variable is not assigned in its source file."""

    def __init__(self, name: str, path: Path) -> None:
        super().__init__(f"{name} is not assigned in {path}")


def _assigned_calls(nodes: list[ast.stmt], name: str) -> list[ast.expr]:
    """Return every value assigned to *name* in *nodes*, in source order (top level only)."""
    return [
        node.value
        for node in nodes
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)
    ]


def _handler_nodes(tree: ast.Module) -> list[ast.stmt]:
    """Statements inside ``except`` handlers of module-level ``try`` blocks."""
    found: list[ast.stmt] = []
    for node in tree.body:
        if isinstance(node, ast.Try):
            for handler in node.handlers:
                found.extend(handler.body)
    return found


def _flags_from_node(node: ast.expr | None) -> int:
    """Evaluate a flags argument built only from ``re.<FLAG>`` names joined by ``|``."""
    if node is None:
        return 0
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _flags_from_node(node.left) | _flags_from_node(node.right)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "re":
        flag = getattr(re, node.attr, None)
        if isinstance(flag, re.RegexFlag):
            return int(flag)
    raise ValueError("flags are not plain re.<FLAG> names")


def _compile_literal(value: ast.expr) -> re.Pattern[str]:
    """Compile *value* when it is exactly ``re.compile(<string literal>[, flags])``."""
    func = value.func if isinstance(value, ast.Call) else None
    is_re_compile = (
        isinstance(func, ast.Attribute)
        and func.attr == "compile"
        and isinstance(func.value, ast.Name)
        and func.value.id == "re"
    )
    if not is_re_compile or value.keywords or not 1 <= len(value.args) <= 2:
        raise ValueError("not a plain re.compile(<string literal>[, flags]) call")
    pattern = ast.literal_eval(value.args[0])
    if not isinstance(pattern, str):
        raise ValueError("the pattern is not a string literal")
    flags = _flags_from_node(value.args[1] if len(value.args) == 2 else None)
    return re.compile(pattern, flags)


def load_pattern(path: Path, name: str) -> re.Pattern[str]:
    """Compile the regex assigned to *name* in the source file *path*.

    The last module-level assignment wins; when there is none, the last
    assignment inside a module-level ``except`` handler (the import fallback)
    is used.

    Raises:
        PatternNotFoundError: when no assignment of *name* exists in the file.
        RuleLoadError: when the file cannot be read or parsed, or the assigned
            value is anything but ``re.compile(<string literal>[, flags])``.
    """
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, ValueError) as exc:
        raise RuleLoadError(f"cannot read {name} from {path}: {exc}") from exc
    values = _assigned_calls(tree.body, name) or _assigned_calls(_handler_nodes(tree), name)
    if not values:
        raise PatternNotFoundError(name, path)
    try:
        return _compile_literal(values[-1])
    except (ValueError, TypeError, SyntaxError, re.error) as exc:
        raise RuleLoadError(f"{name} in {path} is not loadable: {exc}") from exc


def load_rules(layout: Path, source_dir: Path | None) -> dict[str, re.Pattern[str]]:
    """Load every rule's pattern, keyed by rule name, in comparison order."""
    rules = {rule: load_pattern(layout / rel, var) for rule, (rel, var) in _RULE_SOURCES.items()}
    if source_dir is not None:
        rules["R2src"] = load_pattern(source_dir / "check_test_ac_tags.py", "COVERS_REGEX")
    return rules


def iter_test_files(test_root: Path):
    """Yield every Python/TypeScript file under *test_root*, skipping vendored directories."""
    for dirpath, dirnames, filenames in os.walk(test_root):
        dirnames[:] = sorted(d for d in dirnames if d not in _EXCLUDED_DIRS)
        for name in sorted(filenames):
            if Path(name).suffix in _SUFFIXES:
                yield Path(dirpath) / name


def file_records(path: Path) -> list[tuple[str, str | None, str]]:
    """Return ``(line, enclosing_function, value)`` for every tag-marker line of *path*."""
    records: list[tuple[str, str | None, str]] = []
    function: str | None = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        func_match = _FUNCTION_RE.match(line)
        if func_match:
            function = func_match.group(1)
        marker = _MARKER_RE.search(line)
        if marker:
            records.append((line, function, marker.group(1)))
    return records


def compare(test_root: Path, rules: dict[str, re.Pattern[str]]) -> tuple[int, list[dict]]:
    """Run every rule over every record; return ``(record_count, disagreements)``."""
    count = 0
    disagreements: list[dict] = []
    for path in iter_test_files(test_root):
        try:
            records = file_records(path)
        except OSError as exc:
            print(f"[check-coverage-tag-parity] cannot read {path}: {exc}", file=sys.stderr)
            continue
        for line, function, value in records:
            count += 1
            verdicts = {rule: bool(pattern.search(line)) for rule, pattern in rules.items()}
            if len(set(verdicts.values())) > 1:
                disagreements.append(
                    {
                        "value": value,
                        "file": str(path),
                        "function": function,
                        "accepted_by": [r for r, ok in verdicts.items() if ok],
                        "rejected_by": [r for r, ok in verdicts.items() if not ok],
                    }
                )
    return count, disagreements


def format_block(disagreements: list[dict]) -> str:
    """Human-readable block message naming value, file and the diverging rules."""
    lines = ["BLOCKED: coverage-tag recognition rules disagree:"]
    for item in disagreements:
        lines.append(
            f"  value {item['value']!r} in {item['file']} (function {item['function']}): "
            f"accepted by {', '.join(item['accepted_by'])}; "
            f"rejected by {', '.join(item['rejected_by'])}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point; prints the JSON verdict and returns the exit status."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-root", required=True, type=Path)
    parser.add_argument("--source-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    layout = _HERE.parent
    try:
        rules = load_rules(layout, args.source_dir)
    except RuleLoadError as exc:
        print(f"BLOCKED: coverage-tag parity cannot compare the rules: {exc}", file=sys.stderr)
        print(json.dumps({"rules": [], "records": 0, "disagreements": [], "ok": False, "error": str(exc)}))
        return 1
    count, disagreements = compare(args.test_root, rules)
    ok = not disagreements
    if not ok:
        print(format_block(disagreements), file=sys.stderr)
    print(json.dumps({"rules": list(rules), "records": count, "disagreements": disagreements, "ok": ok}))
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, SyntaxError) as exc:
        print(f"[check-coverage-tag-parity] unexpected error, skipping: {exc}", file=sys.stderr)
        sys.exit(0)
