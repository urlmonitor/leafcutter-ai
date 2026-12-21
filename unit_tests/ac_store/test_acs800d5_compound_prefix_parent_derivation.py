"""
MODULE: unit_tests/ac_store/test_acs800d5_compound_prefix_parent_derivation.py
GOAL: Cover ACS-800d-5 — a compound-prefix AC id is derived as a ROOT, not as
    the child of a parent nobody ever authored.

=== The defect ===

``config/ac_store_schema.json`` deliberately accepts compound-prefix ids; its
own field description names "compound-prefix forms (e.g. KM-DBF-001)" as
supported. But ``derive_parent_id`` recognised only the single-prefix root
shape ``PREFIX-NNN``, so ``KM-KQS-001`` fell through to "strip the last
segment" and yielded the phantom parent ``KM-KQS``. Every compound-prefix
record (KM-ADM, KM-DBF, KM-KGS, KM-KQS, KM-VIS) was reported as an orphan of
a parent that does not exist, and the parent/child hooks silently skipped
them (KI-KM-007).

=== Why three implementations are asserted together ===

The derivation is implemented three times, twice on purpose (the hook copies are
self-contained to avoid path manipulation at hook runtime):

    scripts/ac_store/ac_parent_id.py                        (canonical)
    templates/scripts/commit_guardian/check_ac_limits.py    (child-limit guard)
    scripts/ac_store/scan_ac_store.py                       (store scanner)

Fixing one and not the others yields a store that disagrees with itself — a
record that is a root to one caller and an orphan to another. The parity test
below is the guard against a partial fix; it is deliberately data-driven over
all three callables so a fourth copy added later is a one-line change here.

=== Scope ===

This is a migration-window compatibility fix. ACS-800e-4 replaces name-derived
position with a metadata lookup and retires the routine outright. Nothing here
should make that replacement harder.
"""
from __future__ import annotations

import importlib.util as _ilu
import re
import sys
import unittest
from collections.abc import Callable
from pathlib import Path

import yaml

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_AC_STORE_DIR = _REPO_ROOT / "scripts" / "ac_store"
sys.path.insert(0, str(_AC_STORE_DIR))

from ac_parent_id import derive_parent_id, is_root_ac  # noqa: E402
from scan_ac_store import derive_parent_id as scanner_derive_parent_id  # noqa: E402

_CHECK_AC_LIMITS = (
    _REPO_ROOT / "templates" / "scripts" / "commit_guardian" / "check_ac_limits.py"
)


def _load_check_ac_limits():
    """Load the child-limit guard from its canonical template path.

    Returns:
        The loaded module. A missing template file raises from exec_module.
    """
    spec = _ilu.spec_from_file_location("_acs800d5_check_ac_limits", _CHECK_AC_LIMITS)
    mod = _ilu.module_from_spec(spec)
    sys.modules["_acs800d5_check_ac_limits"] = mod
    spec.loader.exec_module(mod)
    return mod


_limits_mod = _load_check_ac_limits()

# Every independent implementation of the derivation, asserted in lockstep.
_IMPLEMENTATIONS: list[tuple[str, Callable[[str], str | None]]] = [
    ("ac_parent_id.derive_parent_id", derive_parent_id),
    ("check_ac_limits._derive_parent_id", _limits_mod._derive_parent_id),
    ("scan_ac_store.derive_parent_id", scanner_derive_parent_id),
]

# (ac_id, expected_parent) — compound-prefix cases.
_COMPOUND_CASES: list[tuple[str, str | None]] = [
    ("KM-KQS-001", None),
    ("KM-ADM-001", None),
    ("KM-DBF-014", None),
    ("KM-VIS-001", None),
    ("KM-KGS-100", None),
    ("KM-ADM-100a", "KM-ADM-100"),
    ("KM-KGS-100e", "KM-KGS-100"),
    ("KM-KGS-100e-3", "KM-KGS-100e"),
]

# The second shape the derivation lagged behind: an alpha sub-level with a
# trailing digit. The schema's id pattern allows "[a-z]\d*" here, so BP-800a2 is
# a valid L1 sibling of BP-800a — but "[a-z]+$" did not match it, so it fell to
# rule 3 and derived the phantom parent "BP". Found by the real-store test in
# this file, not by hand: the fixture cases were all compound-prefix.
_ALPHA_DIGIT_CASES: list[tuple[str, str | None]] = [
    ("BP-800a2", "BP-800"),
    ("ACS-100b3", "ACS-100"),
    ("KM-KGS-100e2", "KM-KGS-100"),
]

# Single-prefix cases that already resolve correctly and must not move.
_REGRESSION_CASES: list[tuple[str, str | None]] = [
    ("ACS-100", None),
    ("BO-1700", None),
    ("FIN-001", None),
    ("ACS-100a", "ACS-100"),
    ("BO-1700a", "BO-1700"),
    ("ACS-300h-1", "ACS-300h"),
    ("ACS-300h-2-i", "ACS-300h-2"),
    ("KM-200", None),
    ("KM-200f", "KM-200"),
]


class TestCompoundPrefixIsARoot(unittest.TestCase):
    """ACS-800d-5: a compound-prefix id is a root, not an orphan."""

    def test_acs800d5_compound_prefix_id_derives_no_parent(self) -> None:
        # covers: ACS-800d-5
        """`KM-KQS-001` is a root; before the fix it derived the phantom `KM-KQS`."""
        for ac_id, expected in _COMPOUND_CASES:
            with self.subTest(ac_id=ac_id):
                self.assertEqual(
                    derive_parent_id(ac_id),
                    expected,
                    f"derive_parent_id({ac_id!r}) must be {expected!r}. A compound "
                    "prefix is part of the prefix, not a numeric segment.",
                )

    def test_acs800d5_compound_prefix_root_reports_as_root(self) -> None:
        # covers: ACS-800d-5
        """`is_root_ac` must agree with `derive_parent_id` on compound ids."""
        for ac_id, expected_parent in _COMPOUND_CASES:
            with self.subTest(ac_id=ac_id):
                self.assertEqual(
                    is_root_ac(ac_id),
                    expected_parent is None,
                    f"is_root_ac({ac_id!r}) disagrees with derive_parent_id.",
                )

    def test_acs800d5_alpha_sublevel_with_trailing_digit_derives_its_root(self) -> None:
        # covers: ACS-800d-5
        """`BP-800a2` is an L1 under `BP-800`, not a child of the bare prefix.

        The schema allows `[a-z]\\d*` at the sub-level position. Before the fix
        the alpha pattern required `[a-z]+$`, so this shape fell through to
        "strip the last segment" and produced the phantom parent `BP`.
        """
        for ac_id, expected in _ALPHA_DIGIT_CASES:
            with self.subTest(ac_id=ac_id):
                self.assertEqual(
                    derive_parent_id(ac_id),
                    expected,
                    f"derive_parent_id({ac_id!r}) must be {expected!r}.",
                )

    def test_acs800d5_single_prefix_answers_are_unchanged(self) -> None:
        # covers: ACS-800d-5
        """Widening the shape must not move any answer that is right today."""
        for ac_id, expected in _REGRESSION_CASES:
            with self.subTest(ac_id=ac_id):
                self.assertEqual(
                    derive_parent_id(ac_id),
                    expected,
                    f"Regression: derive_parent_id({ac_id!r}) changed.",
                )


class TestAllImplementationsAgree(unittest.TestCase):
    """ACS-800d-5: a partial fix is worse than no fix."""

    def test_acs800d5_three_implementations_return_the_same_parent(self) -> None:
        # covers: ACS-800d-5
        """The canonical routine, the child-limit guard and the scanner agree.

        Guards the specific failure mode where one copy is fixed and the other
        two are missed, so a record is a root to one caller and an orphan to
        another.
        """
        for ac_id, expected in _COMPOUND_CASES + _ALPHA_DIGIT_CASES + _REGRESSION_CASES:
            answers = {name: fn(ac_id) for name, fn in _IMPLEMENTATIONS}
            with self.subTest(ac_id=ac_id):
                self.assertEqual(
                    set(answers.values()),
                    {expected},
                    f"Implementations disagree for {ac_id!r}: {answers}",
                )


class TestRealStoreHasNoPhantomParents(unittest.TestCase):
    """ACS-800d-5: verified against the real store, not a fixture."""

    ids: set[str]

    @classmethod
    def setUpClass(cls) -> None:
        store = _REPO_ROOT / "docs" / "acceptance-criteria"
        cls.ids = set()
        for path in store.rglob("*.yaml"):
            if path.name == "index.yaml":
                continue
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
            except (OSError, yaml.YAMLError):
                continue
            if isinstance(data, dict) and isinstance(data.get("id"), str):
                cls.ids.add(data["id"])

    def test_acs800d5_no_compound_prefix_record_is_orphaned(self) -> None:
        # covers: ACS-800d-5
        """Zero records in the real store derive a parent that could never be an
        AC id because their family qualifier or trailing digit was misread.

        A fixture cannot show this: the bug is a property of the ids actually in
        the store.
        """
        self.assertGreater(len(self.ids), 1000, "AC store did not load; test is vacuous.")

        phantom: dict[str, str] = {}
        for ac_id in sorted(self.ids):
            parent = derive_parent_id(ac_id)
            if parent is not None and parent not in self.ids:
                phantom[ac_id] = parent

        # Two very different things produce a parent that is not in the store,
        # and only one of them is this AC's subject:
        #
        #   derivation artefact — the derived string could never BE an AC id
        #     ("KM-KQS", "BP"). Nothing was missing; the routine invented it.
        #     This is the defect, and it must be zero.
        #
        #   un-authored record — the derived string is a perfectly well-formed
        #     id ("ACS-200", "UXP-210", "GE-114") that nobody ever wrote. A real
        #     store gap, tracked separately, and NOT fixable by a regex.
        #
        # The test asserts only the first. Asserting a hardcoded list of the
        # second would silently understate the gap as the store changes.
        well_formed_id = re.compile(r"^[A-Z]{2,6}(?:-[A-Z]{2,6})?-[0-9]{3,}[a-z0-9-]*$")
        artefacts = {
            child: parent
            for child, parent in phantom.items()
            if not well_formed_id.match(parent)
        }
        self.assertEqual(
            artefacts,
            {},
            "Derivation invented a parent that could never be an AC id "
            f"(not merely an un-authored one): {sorted(artefacts.items())[:10]}",
        )


if __name__ == "__main__":
    unittest.main()
