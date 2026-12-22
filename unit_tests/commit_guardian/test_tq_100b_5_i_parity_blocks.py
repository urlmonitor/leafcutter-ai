"""
MODULE: unit_tests/commit_guardian/test_tq_100b_5_i_parity_blocks.py
GOAL: RED stubs for TQ-100b-5-i -- the three-run falsifiability proof of the
    coverage-tag parity check, always through the SAME entry point (the copied
    deployed check_coverage_tag_parity.py) over the SAME on-disk probe tree.
    Run 1 agree/pass, run 2 one rule changed -> block, run 3 mirrored -> pass.
    Contract: unit_tests/ac_store/_tq_100b_support.py. The temp project holds the
    deployed ac_store + commit_guardian copies and R2's template source.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ac_store"))
import _tq_100b_support as sup  # noqa: E402


def _project(tmp: str):
    root = Path(tmp)
    guardian = sup.copy_deployed_project(root, with_source=True)
    return root, guardian, root / "source", sup.make_probe_tree(root)


def _run(guardian, tree, source):
    return sup.run_parity(guardian, tree, source_dir=source)


def _mirror(root: Path, guardian: Path, source: Path, rule: str) -> None:
    """Mirror the change into one rule; R2 goes into its SOURCE then is rebuilt (copied)."""
    if rule == "R2":
        sup.apply_change(root, "R2src", target=source / "check_test_ac_tags.py")
        shutil.copy2(source / "check_test_ac_tags.py", guardian / "check_test_ac_tags.py")
    else:
        sup.apply_change(guardian.parent, rule)


@pytest.mark.shared_layout_reader
@pytest.mark.usefixtures("shared_reference_layout")
class TestParityBlocks(unittest.TestCase):
    def test_agreeing_readers_pass_through_the_parity_entry_point(self):
        # covers: TQ-100b-5-i
        # angle: criterion
        """Run 1 of 3: unmodified readers, committed tree AND probe tree, exit 0."""
        with tempfile.TemporaryDirectory() as tmp:
            _, guardian, source, tree = _project(tmp)
            for target in (sup.UNIT_TESTS, tree):
                rc, payload, out, err = _run(guardian, target, source)
                self.assertIsNotNone(payload, f"no verdict: {out!r} {err[-800:]!r}")
                self.assertEqual((0, True, []), (rc, payload["ok"], payload["disagreements"]))

    def test_one_sided_reader_change_blocks_at_the_same_entry_point(self):
        # covers: TQ-100b-5-i
        # angle: reachability
        """Run 2 of 3 (must_block): R1 changed, identical entry point and tree ->
        non-zero exit and ok false; a cosmetic-only edit to R1 does not block."""
        with tempfile.TemporaryDirectory() as tmp:
            root, guardian, source, tree = _project(tmp)
            self.assertEqual(0, _run(guardian, tree, source)[0])
            sup.apply_cosmetic(guardian.parent / "ac_store" / "test_enforcement.py")
            rc_c, cosmetic, _, _ = _run(guardian, tree, source)
            self.assertEqual((0, True), (rc_c, (cosmetic or {}).get("ok")))
            sup.apply_change(guardian.parent, "R1")
            rc, payload, out, err = _run(guardian, tree, source)
            self.assertNotEqual(0, rc, "a one-sided recognition change did not block")
            self.assertFalse(payload["ok"])
            self.assertEqual(1, len(payload["disagreements"]))

    def test_block_output_names_the_diverging_capture_and_the_reader_that_changed(self):
        # covers: TQ-100b-5-i
        # angle: failure
        """The blocking message names the captured value, the file, and the rules
        that accepted it versus the rule that changed (operands, not a count)."""
        with tempfile.TemporaryDirectory() as tmp:
            root, guardian, source, tree = _project(tmp)
            sup.apply_change(guardian.parent, "R1")
            rc, payload, out, err = _run(guardian, tree, source)
            self.assertNotEqual(0, rc)
            found = payload["disagreements"][0]
            self.assertEqual("QQ-777", found["value"])
            self.assertTrue(found["file"].endswith("test_probe.py"), found["file"])
            self.assertEqual(["R1"], found["rejected_by"])
            self.assertEqual(["R1f", "R2", "R2src", "R3"], sorted(found["accepted_by"]))
            text = out + err
            for operand in ("QQ-777", "test_probe.py", "R1"):
                self.assertIn(operand, text)

    def test_mirroring_the_change_into_the_second_reader_source_restores_pass(self):
        # covers: TQ-100b-5-i
        # angle: seam
        """Run 3 of 3: mirror into every other rule; R2 via its SOURCE then rebuilt.
        Mirroring only the deployed copy of R2 must not clear the block."""
        with tempfile.TemporaryDirectory() as tmp:
            root, guardian, source, tree = _project(tmp)
            sup.apply_change(guardian.parent, "R1")
            self.assertNotEqual(0, _run(guardian, tree, source)[0])
            for rule in ("R1f", "R3"):
                _mirror(root, guardian, source, rule)
            sup.apply_change(guardian.parent, "R2")  # deployed copy ONLY, source untouched
            rc, payload, _, _ = _run(guardian, tree, source)
            self.assertNotEqual(0, rc, "mirroring only the deployed copy must not suffice")
            self.assertIn("R2src", payload["disagreements"][0]["accepted_by"])
            _mirror(root, guardian, source, "R2")
            rc2, payload2, out, err = _run(guardian, tree, source)
            self.assertEqual((0, True, []), (rc2, payload2["ok"], payload2["disagreements"]), err[-600:])

    def test_mirroring_into_only_some_of_the_remaining_rules_still_blocks(self):
        # covers: TQ-100b-5-i
        # angle: reachability
        """R1 changed; mirror into the remaining rules one at a time. Every proper
        subset still blocks and the un-mirrored rules are named as the accepting side."""
        with tempfile.TemporaryDirectory() as tmp:
            root, guardian, source, tree = _project(tmp)
            sup.apply_change(guardian.parent, "R1")
            mirrored: list[str] = []
            for rule in ("R1f", "R2", "R3"):
                rc, payload, _, _ = _run(guardian, tree, source)
                self.assertNotEqual(0, rc, f"cleared too early with only {mirrored} mirrored")
                accepted = set(payload["disagreements"][0]["accepted_by"])
                self.assertIn(rule, accepted)
                _mirror(root, guardian, source, rule)
                mirrored.append(rule)
            rc, payload, _, _ = _run(guardian, tree, source)
            self.assertEqual((0, True), (rc, payload["ok"]))


# --- review findings on TQ-100b-5-i: fail closed, and actually registered -------
# rule -> (file relative to the deployed scripts dir, name of the pattern variable)
_RULE_SOURCES = {
    "R1": ("ac_store/test_enforcement.py", "COVERS_TAG_RE"),
    "R1f": ("commit_guardian/check_done_proof.py", "COVERS_TAG_RE"),
    "R2": ("commit_guardian/check_test_ac_tags.py", "COVERS_REGEX"),
    "R3": ("commit_guardian/check_ac_coverage.py", "_COVERS_REGEX"),
}
_GUARDIAN_MANIFEST = sup.SOURCE_GUARDIAN_TEMPLATES / "commit_guardian.json"


def _registered_parity_entries(hooks: list[dict]) -> list[dict]:
    return [h for h in hooks if sup.PARITY_SCRIPT in str(h.get("entry", "")) + str(h.get("script", ""))]


@pytest.mark.shared_layout_reader
@pytest.mark.usefixtures("shared_reference_layout")
class TestParityFailsClosed(unittest.TestCase):
    def test_a_rule_whose_pattern_cannot_be_found_blocks_instead_of_passing(self):
        # covers: TQ-100b-5-i
        # angle: discrimination
        # must_catch: a rule whose pattern variable is missing is skipped with exit 0 (fail-open catch-all)
        """Remove each rule's pattern assignment from its (copied, deployed) source
        file in turn: the check must exit non-zero and name the missing pattern and
        its file, never exit 0 having compared fewer rules. Control: untouched run is 0."""
        problems: list[str] = []
        for rule, (rel, var) in _RULE_SOURCES.items():
            with tempfile.TemporaryDirectory() as tmp:
                _, guardian, source, tree = _project(tmp)
                self.assertEqual(0, _run(guardian, tree, source)[0], "control run must pass")
                path = guardian.parent / rel
                text = path.read_text(encoding="utf-8")
                self.assertIn(var + " = ", text, f"{rule}: {var} is not assigned in {rel}")
                path.write_text(text.replace(var + " = ", var + "_RENAMED = "), encoding="utf-8")
                rc, payload, out, err = _run(guardian, tree, source)
                said = out + err
                if rc == 0:
                    problems.append(f"{rule}: exit 0 with its pattern {var} gone from {rel}")
                elif var not in said or Path(rel).name not in said:
                    problems.append(f"{rule}: blocked without naming {var} and {Path(rel).name}: {said[-300:]!r}")
        self.assertEqual([], problems)

    def test_a_rule_source_file_that_cannot_be_read_blocks(self):
        # covers: TQ-100b-5-i
        # angle: failure
        """The second fail-open path: a rule's source file is absent. Same entry
        point, same tree; the verdict must be a block that names the file."""
        with tempfile.TemporaryDirectory() as tmp:
            _, guardian, source, tree = _project(tmp)
            (guardian / "check_ac_coverage.py").unlink()
            rc, _, out, err = _run(guardian, tree, source)
            self.assertNotEqual(0, rc, "a missing rule source must not pass silently")
            self.assertIn("check_ac_coverage.py", out + err)


class TestParityCheckIsRegistered(unittest.TestCase):
    def test_parity_check_has_a_blocking_hook_entry_in_the_guardian_manifest(self):
        # covers: TQ-100b-5-i
        # angle: reachability
        # must_catch: script added to the guardian directory but named by no hooks_manifest entry
        """The shipped manifest names the parity script in a pre-commit hook entry
        that is not switched off and that passes the required --test-root argument
        (without it the real invocation would exit 2 on every commit)."""
        hooks = json.loads(_GUARDIAN_MANIFEST.read_text(encoding="utf-8"))["hooks_manifest"]["hooks"]
        entries = _registered_parity_entries(hooks)
        self.assertEqual(1, len(entries), f"parity script registered {len(entries)} times")
        entry = entries[0]
        self.assertIn("pre-commit", entry.get("stages", ["pre-commit"]))
        self.assertIsNot(entry.get("enabled"), False, "registered but switched off does not block")
        self.assertIn("--test-root", entry["entry"])
        self.assertIn("run_hook.py", entry["entry"], "other guardian hooks run through run_hook.py")

    @pytest.mark.shared_layout_reader
    @pytest.mark.usefixtures("shared_reference_layout")
    def test_built_pre_commit_config_invokes_the_parity_check(self):
        # covers: TQ-100b-5-i
        # angle: deployed
        """A real build.py deploy emits a .pre-commit-config.yaml hook whose entry
        runs the deployed parity script, so a source-tree-only registration is not enough."""
        import yaml

        layout = sup.deployed_scripts_dir().parent
        configs = [layout / ".pre-commit-config.yaml", layout.parent / ".pre-commit-config.yaml"]
        found = []
        for config in (c for c in configs if c.is_file()):
            for repo in yaml.safe_load(config.read_text(encoding="utf-8")).get("repos", []):
                found += [h for h in repo.get("hooks", []) if sup.PARITY_SCRIPT in str(h.get("entry", ""))]
        self.assertEqual(1, len(found), f"built pre-commit config invokes the parity script {len(found)} times")
        self.assertIn("--test-root", found[0]["entry"])


if __name__ == "__main__":
    unittest.main()
