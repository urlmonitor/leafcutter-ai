"""
MODULE: unit_tests/commit_guardian/test_bo_2900g_2_iii.py
COVERS: BO-2900g-2-iii

GOAL: the declares_side_effect derivation must read negation. A Then clause
stating that a write does NOT happen ("no ticket file is written", "nothing is
written to disk", "is not persisted") must derive False, so the check-ac-schema
gate neither demands the declaration nor rejects an authored false. The same
phrasing without the negator must still derive True and still be demanded, and
a negator in one statement must not cancel an affirmative write in a later,
separate statement.

The negated phrases are lifted verbatim from real records that the
negation-blind derivation marked (KI-CG-014): TKT-600b-5, ACS-1100b-2,
BO-2000g-2-i and ACS-500e-1-i.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT / "templates" / "scripts" / "commit_guardian"))

from _ac_side_effect_validators import (  # noqa: E402
    derive_declares_side_effect,
    validate_declares_side_effect,
)

_HOOK_SCRIPT = _REPO_ROOT / "templates" / "scripts" / "commit_guardian" / "check_ac_schema.py"
_SCHEMA_FILE = _REPO_ROOT / "config" / "ac_store_schema.json"

# The opening of the gate's missing-declaration demand, as validate_declares_side_effect
# words it.
_DEMAND_TEXT = "criteria assert a durable, observable effect"

# Verbatim (or verbatim tails of) negated Then clauses from real records.
_NEGATED_THEN_CLAUSES = (
    # TKT-600b-5
    "Then generation refuses,\n"
    "And the process exits non-zero,\n"
    "And no ticket file is written.\n",
    # ACS-1100b-2
    "Then the count satisfies the coverage requirement for this surface, so no\n"
    "  second traversal of the AC tree is written to produce a total for it.\n",
    # BO-2000g-2-i
    "Then each call is refused in the same way as any other unregistered writer or\n"
    "  unknown category, and no feedback record is written,\n",
    # ACS-500e-1-i
    "Then the error names all ACs in the cycle,\n"
    "  And the circular depends_on addition is not persisted.\n",
    # The KI's own shape: "nothing ... is written".
    "Then nothing is written to disk and the caller receives the parsed value.\n",
)


def _record(criteria: str, **extra: object) -> dict[str, object]:
    """Build a minimal AC-shaped dict carrying the given criteria text."""
    return {"id": "ZZ-2900g-2-iii-fixture", "criteria": criteria, **extra}


def _given_when(then_text: str) -> str:
    return "Given a request\nWhen the tool runs\n" + then_text


class TestNegatedWritesNeedNoDeclaration:
    def test_bo_2900g_2_iii_negated_write_clause_needs_no_declaration(self) -> None:
        # covers: BO-2900g-2-iii
        """Each negated clause derives False and is accepted absent or authored false."""
        for then_text in _NEGATED_THEN_CLAUSES:
            record = _record(_given_when(then_text))
            assert derive_declares_side_effect(record) is False, then_text
            assert validate_declares_side_effect(Path("x.yaml"), record) == [], then_text
            authored_false = _record(_given_when(then_text), declares_side_effect=False)
            assert validate_declares_side_effect(Path("x.yaml"), authored_false) == [], then_text


class TestAffirmativeWritesAreStillDemanded:
    def test_bo_2900g_2_iii_affirmative_write_clause_is_still_demanded(self) -> None:
        # covers: BO-2900g-2-iii
        """The same phrasing without the negator still derives True and is demanded."""
        affirmative = (
            "Then a ticket file is written.\n",
            "Then the circular depends_on addition is persisted.\n",
            "Then the record is written to disk and the caller receives the value.\n",
        )
        for then_text in affirmative:
            record = _record(_given_when(then_text))
            assert derive_declares_side_effect(record) is True, then_text
            errors = validate_declares_side_effect(Path("x.yaml"), record)
            assert len(errors) == 1 and _DEMAND_TEXT in errors[0], then_text
            authored_false = _record(_given_when(then_text), declares_side_effect=False)
            assert validate_declares_side_effect(Path("x.yaml"), authored_false), then_text


class TestNegationStaysInsideItsStatement:
    def test_bo_2900g_2_iii_negation_does_not_leak_across_clauses(self) -> None:
        # covers: BO-2900g-2-iii
        """A negator in an earlier, separate statement does not cancel a later write."""
        separated = (
            # comma boundary
            "Then no error is raised, a record file is written to disk.\n",
            # line-initial And
            "Then the run does not stop\n  And a record file is written to disk.\n",
            # joining "and" inside one sentence
            "Then nothing is printed and the record file is written to disk.\n",
            # one negated and one affirmative write in the same Then
            "Then no ticket file is written,\n  And the manifest is persisted.\n",
        )
        for then_text in separated:
            assert derive_declares_side_effect(_record(_given_when(then_text))) is True, then_text


_NEGATED_YAML = textwrap.dedent("""\
    id: ZZ-2900g-2-iii-neg
    title: "Fixture asserting that no file is written"
    component: build-orchestration
    components:
      - build_orchestration
    status: active
    criteria: |
      Given a request that is refused
      When the tool runs
      Then the process exits non-zero
        And no ticket file is written.
    priority: medium
    readiness: draft
""")

_AFFIRMATIVE_YAML = _NEGATED_YAML.replace("ZZ-2900g-2-iii-neg", "ZZ-2900g-2-iii-pos").replace(
    "no ticket file is written", "a ticket file is written"
)


def _run_hook(root: Path, staged: list[Path]) -> str:
    env = os.environ.copy()
    env["HOOK_ROOT"] = str(root)
    env["HOOK_TEST_STAGED_FILES"] = os.pathsep.join(str(p) for p in staged)
    result = subprocess.run(
        [sys.executable, str(_HOOK_SCRIPT)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout + result.stderr


class TestDeployedGate:
    def test_bo_2900g_2_iii_deployed_gate_accepts_negated_and_demands_affirmative(self) -> None:
        # covers: BO-2900g-2-iii
        """The real hook script raises no declaration demand on the negated record only."""
        assert _HOOK_SCRIPT.is_file(), f"hook script missing: {_HOOK_SCRIPT}"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            shutil.copy2(_SCHEMA_FILE, root / "config" / "ac_store_schema.json")
            ac_dir = root / "docs" / "acceptance-criteria"
            ac_dir.mkdir(parents=True)
            negated = ac_dir / "ZZ-2900g-2-iii-neg.yaml"
            negated.write_text(_NEGATED_YAML, encoding="utf-8")
            affirmative = ac_dir / "ZZ-2900g-2-iii-pos.yaml"
            affirmative.write_text(_AFFIRMATIVE_YAML, encoding="utf-8")

            negated_out = _run_hook(root, [negated])
            affirmative_out = _run_hook(root, [affirmative])

        assert _DEMAND_TEXT not in negated_out, negated_out
        assert _DEMAND_TEXT in affirmative_out, affirmative_out
