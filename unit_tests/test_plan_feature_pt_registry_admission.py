"""
Template-text tests for new-entity admission to entity_registry (product-truth PT phase).

Split out of test_plan_feature_pt_phase.py (ACD-1300e-3) so that file stays within its size
ratchet; the test class is moved unchanged.
"""

from __future__ import annotations

import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]


class TestEntityRegistryAdmissionInstruction(unittest.TestCase):
    """GAP 1 -- new-entity admission to entity_registry is owned by mock-data-author.

    The registry-admission behaviour is a PROMPT instruction (exercised for real by
    the plant-reviews E2E, which introduced a net-new `Review` entity). A prompt
    cannot be driven through the E2 harness, so we assert the template now carries an
    explicit, unambiguous admission step and that pt-classifier no longer misattributes
    registry ownership to the generator/validator.
    """

    def _read(self, rel: str) -> str:
        return (_REPO_ROOT / rel).read_text(encoding="utf-8")

    def test_mock_data_author_admits_new_entities_to_registry(self) -> None:
        text = self._read("templates/agents/mock-data-author.md")
        # The template must now tell the agent to ADD a genuinely-new entity name to
        # the authoritative entity_registry array itself.
        self.assertIn("entity_registry", text)
        self.assertIn("Admit a genuinely-new entity yourself (MANDATORY)", text)
        # It must state the registry is authoritative / hand-maintained, NOT generator-derived.
        lowered = text.lower()
        self.assertIn("authoritative", lowered)
        self.assertTrue(
            "not a generator-derived field" in lowered or "never touches `entity_registry`" in text,
            msg="template must state entity_registry is not generator-derived",
        )
        # It must tie the admission to the same index.json edit as the artifacts[] registration.
        self.assertIn("artifacts[]", text)
        self.assertIn("SAME `index.json` edit", text)

    def test_pt_classifier_points_registry_write_to_mock_data_author(self) -> None:
        """The classifier still must not write the registry, but the
        rationale must no longer claim the generator/validator own it -- it
        points at mock-data-author.
        """
        text = self._read("templates/agents/pt-classifier.md")
        self.assertIn("mock-data-author", text)
        self.assertNotIn("do not add to `entity_registry` (the generator/validator own it)", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
