"""
MODULE: _linkage_scope
GOAL: Decide which done ACs the zero-coverage rule applies to, and apply the
    shrink-only coverage-debt baseline (TQ-100c-3).
BUSINESS CONTEXT: Only a done leaf (L2/L3) AC whose change is code needs a
    protecting test; L0/L1 parents and docs, prompt, config and pipeline ACs
    are not reported.  Old coverage debt is listed in a committed baseline that
    may only shrink, so the check can block CI without a mass backfill.
ARCHITECTURE: Pure helpers plus one store reader.  ``load_ac_scope`` reads
    level / change_target / test_required per AC id; ``in_zero_coverage_scope``
    is the predicate; ``split_by_baseline`` partitions gaps into failing and
    tolerated ones and finds baseline entries that gained a test.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

LEAF_LEVELS = frozenset({"L2", "L3"})
CODE_TARGETS = frozenset({"code", "schema"})
_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def load_ac_scope(ac_store_root: str | Path) -> dict[str, dict]:
    """Return ``{ac_id: {level, change_target, test_required}}`` for the store.

    Unreadable or unparseable files are logged to stderr and skipped.
    """
    scope: dict[str, dict] = {}
    for path in sorted(Path(ac_store_root).rglob("*.yaml")):
        try:
            with open(path, encoding="utf-8") as fh:
                data = yaml.load(fh, Loader=_LOADER)  # noqa: S506 - SafeLoader variant
        except (OSError, yaml.YAMLError) as exc:
            print(f"WARNING: linkage scope: cannot read {path}: {exc}", file=sys.stderr)
            continue
        if isinstance(data, dict) and data.get("id"):
            scope[str(data["id"])] = {
                "level": data.get("level"),
                "change_target": data.get("change_target"),
                "test_required": data.get("test_required", True),
            }
    return scope


def in_zero_coverage_scope(meta: dict | None) -> bool:
    """True for a leaf (L2/L3) AC whose change_target is code or schema.

    A list change_target counts when it contains either; a missing change_target
    counts as code; ``test_required: false`` always excludes the AC.
    """
    if not meta or meta.get("test_required") is False:
        return False
    if meta.get("level") not in LEAF_LEVELS:
        return False
    target = meta.get("change_target")
    if target is None:
        return True  # unclassified: treated as code (conservative default)
    targets = set(target) if isinstance(target, list) else {target}
    return bool(targets & CODE_TARGETS)


def load_baseline(path: str | Path) -> set[str]:
    """Return the AC ids listed in the baseline JSON ``{"comment", "ids"}``."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {str(i) for i in data.get("ids", [])}


def split_by_baseline(
    gaps: list[str], baseline: set[str], covered: set[str]
) -> tuple[list[str], list[str], list[str]]:
    """Partition zero-coverage *gaps* against the *baseline*.

    Returns:
        ``(new, tolerated, stale)``: unlisted gaps (fail), listed gaps (reported
        only), and baseline entries whose AC now has a covering test (fail until
        removed).
    """
    new = [g for g in gaps if g not in baseline]
    tolerated = [g for g in gaps if g in baseline]
    stale = sorted(b for b in baseline if b in covered)
    return new, tolerated, stale
