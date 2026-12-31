"""
MODULE: kernel.standalone_agent.families.planning.guard
GOAL: The planning run's own guards: which files a record or a proposal may make it open,
    whether what it read is still what is there, and what a refusal may repeat.
BUSINESS CONTEXT: DK-700a-5-x. A refused run reads nothing outside its grant, repeats no file
    content, and publishes nothing over sources that changed while the provider worked.
ARCHITECTURE: Used at admission and again by the checks and publication. The protected
    patterns are the kernel's shipped deny globs (config/kernel_config.default.json).
"""

from __future__ import annotations

from collections.abc import Iterator
import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from kernel.observability.deny_globs import matches_deny_glob
from kernel.standalone_agent.errors import AdmissionError, fail_admission, fail_output_rejected
from kernel.standalone_agent.families.build_paths import (
    is_permitted, is_plain_relative, resolves_as_written,
)
from kernel.standalone_agent.families.planning import store
from kernel.standalone_agent.families.sources import Sources
from kernel.standalone_agent.paths import ensure_within_read_roots, resolve_in_workspace

_DENY_SOURCE = "config/kernel_config.default.json"
#: How much of an unreadable record a refusal repeats: characters before and after the place,
#: and the longest word of the parser on it.
_AROUND = 30
_PROBLEM = 120
#: Checker messages built from the proposal and the rule alone, never from a file's content.
_SAFE_MESSAGES = (
    "missing io_contracts", "path is outside allowed roots", "path escapes",
    "model is not allowlisted", "unknown contract", "unknown field path",
    "committed JSON Schema differs", "contract needs", "example does not match its receipt",
    "generated consumes/produces", "required wire handoff models missing",
    "missing binding needs", "example contract",
)


def deny_globs(install_root: Path) -> list[str]:
    """The shipped patterns of files that never leave the process."""
    try:
        data = json.loads((install_root / _DENY_SOURCE).read_text(encoding="utf-8"))
        return [str(glob) for glob in data["retrieval"]["deny_globs"]]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        fail_admission(f"Unreadable installed deny rules: {type(exc).__name__}")


def may_open(install_root: Path, workspace: Path, relative: str) -> bool:
    """True for a plain, unprotected, undenied path that names exactly what it spells."""
    return (is_permitted(workspace, relative)
            and not matches_deny_glob(relative.casefold(), deny_globs(install_root)))


def within_roots(sources: Sources, relative: str) -> bool:
    """True when ``relative`` lies inside one granted read root."""
    try:
        path = resolve_in_workspace(sources.workspace, relative, label="named path")
        ensure_within_read_roots(sources.workspace, path, sources.read_roots, label="named path")
    except AdmissionError:
        return False
    return True


def may_open_design(install_root: Path, sources: Sources, relative: str) -> bool:
    """True for a design file the author may be sent: plain, existing, unprotected and granted.

    The UI context and the renderings live in docs/ and its product-truth store, so the stores
    are not excluded here; git's folder, the install and the deny rules are.
    """
    return (is_plain_relative(relative) and resolves_as_written(sources.workspace, relative)
            and not {".git", ".leafcutter"} & set(relative.casefold().split("/"))
            and not matches_deny_glob(relative.casefold(), deny_globs(install_root))
            and (sources.workspace / relative).is_file()
            and within_roots(sources, relative))


def listing(workspace: Path) -> str:
    """A digest of the names of every stored record and product-truth artifact."""
    names = [path.relative_to(workspace).as_posix() for path in store.record_files(workspace)]
    truth = workspace / store.TRUTH_ROOT
    names += sorted(path.relative_to(workspace).as_posix()
                    for suffix in ("*.json", "*.html") for path in truth.rglob(suffix))
    return hashlib.sha256("\n".join(names).encode("utf-8")).hexdigest()


def file_text(path: Path) -> str | None:
    """A file's text with its line endings, or None when it cannot be read as text."""
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            return handle.read()
    except (OSError, UnicodeError):
        return None


def _digest(path: Path) -> str | None:
    """The digest of a file's text as the reader took it, or None when it cannot be read."""
    text = file_text(path)
    return None if text is None else hashlib.sha256(text.encode("utf-8")).hexdigest()


def remember(install_root: Path, sources: Sources, relative: str) -> None:
    """Note a file that is not sent, so that a change to it during the run is still seen."""
    if may_open_design(install_root, sources, relative):
        digest = _digest(sources.workspace / relative)
        if digest is not None:
            sources.seen.setdefault(relative, digest)


def check_unchanged(sources: Sources, listed: str) -> None:
    """Refuse when a file that was read, or the list of stored ids, is no longer the same."""
    changed = sorted(name for name, digest in sources.seen.items()
                     if _digest(sources.workspace / name) != digest)
    if listing(sources.workspace) != listed:
        changed.append("the list of stored records and artifacts")
    if changed:
        fail_output_rejected(
            f"Sources changed during the run: {', '.join(changed[:5])}; nothing was published")


def _named_paths(flow: dict[str, Any]) -> Iterator[str]:
    """Every file a flow's contracts, examples and binding gaps make the checker read."""
    for definition in flow.get("contract_definitions", {}).values():
        if "schema" in definition:
            yield str(definition["schema"])
    for node in [*flow.get("steps", []), *flow.get("branches", [])]:
        contracts = node.get("io_contracts", {})
        for example in contracts.get("examples", []):
            if "source" in example:
                yield str(example["source"].get("path"))
        for gap in contracts.get("missing_bindings", []):
            yield str(gap.get("source"))


def check_named_paths(sources: Sources, install_root: Path, flows: dict[str, Any]) -> None:
    """Hold every path a proposed flow names to the read grant, before the checker runs."""
    globs = deny_globs(install_root)
    for flow in flows.values():
        for relative in _named_paths(flow):
            if not (is_plain_relative(relative) and within_roots(sources, relative)) \
                    or matches_deny_glob(relative.casefold(), globs):
                fail_output_rejected(
                    f"{flow['id']} names a path outside the read roots or a protected one: "
                    f"{relative!r}")
            if (sources.workspace / relative).is_file():
                sources.read(relative, "contract source")


def safe_errors(errors: list[str]) -> list[str]:
    """Checker findings with every message that could repeat a file's content withheld."""
    safe = []
    for error in errors:
        subject, separator, message = error.partition(": ")
        if subject.startswith("contracts ") and separator \
                and not message.startswith(_SAFE_MESSAGES):
            error = f"{subject}: the check failed"
        safe.append(error)
    return safe


class _ReplyLoader(yaml.SafeLoader):
    """A safe loader that accepts no alias."""

    def compose_node(self, parent: Any, index: Any) -> Any:
        """Refuse an alias before it is expanded."""
        if self.check_event(yaml.AliasEvent):
            raise yaml.composer.ComposerError(
                None, None, "aliases are not accepted", self.peek_event().start_mark)
        return super().compose_node(parent, index)

    def construct_object(self, node: Any, deep: bool = False) -> Any:
        """Name the place of a value its type does not allow, such as the 31st of February."""
        try:
            return super().construct_object(node, deep=deep)
        except (ValueError, TypeError) as exc:
            kind = str(node.tag).rpartition(":")[2]
            raise yaml.constructor.ConstructorError(
                None, None, f"this is no valid {kind}", node.start_mark) from exc


def _position(text: str, exc: Exception) -> int | None:
    """Where in the text the author has to look, or None when the error names no place."""
    if isinstance(exc, yaml.reader.ReaderError):
        return int(exc.position)
    mark, start = getattr(exc, "problem_mark", None), getattr(exc, "context_mark", None)
    if mark is None:
        return None
    # An open quote or brace is noticed only where the text ends; its start is what to repair.
    if start is not None and (mark.index >= len(text.rstrip())
                              or "document separator" in str(getattr(exc, "problem", ""))):
        mark = start
    return int(mark.index)


def _place(text: str, exc: Exception) -> str:
    """Where a proposed record stops being readable and why, without repeating the record.

    The author is not sent its refused answer again, so the few characters around the place are
    named too; a line and column alone would point into a text it no longer has.
    """
    position = _position(text, exc)
    if position is None:
        return type(exc).__name__
    start = text.rfind("\n", 0, position) + 1
    line = text[start:].split("\n", 1)[0].rstrip("\r")
    column = position - start
    near = line[max(0, column - _AROUND):column + _AROUND]
    problem = str(getattr(exc, "problem", None) or getattr(exc, "reason", None)
                  or type(exc).__name__)[:_PROBLEM]
    return (f"{problem} at line {text.count(chr(10), 0, position) + 1}, column {column + 1}"
            f"{f', near {near!r}' if near else ''}. Quote a text that holds a colon, a comma, a "
            "number sign, a brace or a quote")


def reply_yaml(name: str, text: str) -> Any:
    """Parse one proposed record; dates read as text."""
    try:
        return store.normalised(yaml.load(text, Loader=_ReplyLoader))
    except yaml.composer.ComposerError as exc:
        fail_output_rejected(
            f"{name} uses a YAML alias or anchor that is not accepted: {_place(text, exc)}")
    except (yaml.YAMLError, ValueError, TypeError, RecursionError, MemoryError) as exc:
        fail_output_rejected(f"{name} is not readable YAML: {_place(text, exc)}")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 23:00 [python-coder]: New module. (#DK-700a-5-x)
# - 2026-12-24 23:45 [python-coder]: A stored rendering that is not sent is remembered too.
#   (#DK-700a-5-x)
# - 2026-12-30 [python-coder]: Unreadable YAML is refused with line, column, problem and the
#   characters around it. (#DK-900d-2-iv)
# ====================================================================
