"""TQ-100c-3: the linkage integrity check blocks CI once scoped and baselined.

Fixture stores come from yaml.safe_dump and tests are tagged on disk; the check
runs as the production CLI (python -m) in a subprocess.  The baseline file is
passed with --baseline as JSON {"comment": str, "ids": [sorted ac ids]}.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

from unit_tests.ac_store import _tq_100c_support as c

REPO_ROOT = c.REPO_ROOT
TAG = c.TAG


def make_store(root: Path, specs: dict[str, dict]) -> Path:
    """Write one AC YAML per id; *specs* gives level, change_target, test_required."""
    domain = root / "fake-domain"
    domain.mkdir(parents=True, exist_ok=True)
    for ac_id, spec in specs.items():
        record = {
            "id": ac_id,
            "title": f"Synthetic AC {ac_id}",
            "component": "fake-domain",
            "level": spec.get("level", "L2"),
            "status": "active",
            "work_status": spec.get("work_status", "done"),
            "readiness": "approved",
            "priority": "medium",
            "criteria": "Synthetic criteria.\n",
            "change_target": spec.get("change_target", "code"),
        }
        if "test_required" in spec:
            record["test_required"] = spec["test_required"]
        (domain / f"{ac_id}.yaml").write_text(yaml.safe_dump(record), encoding="utf-8")
    return root


def write_baseline(path: Path, ids: list[str]) -> Path:
    path.write_text(
        json.dumps({"comment": "shrink-only coverage debt", "ids": sorted(ids)}), encoding="utf-8"
    )
    return path


def run(suite: Path, store: Path, *extra: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "scripts.ac_store.linkage_integrity_check",
         "--test-root", str(suite), "--ac-store-root", str(store), *extra],
        capture_output=True, text=True, timeout=timeout, cwd=str(REPO_ROOT),
    )


class TestBlockingLinkageCheck(unittest.TestCase):
    def test_zero_coverage_reports_only_done_leaf_code_acs(self):
        # covers: TQ-100c-3
        # angle: criterion
        """Done L1 parent, docs L2, prompt L2 are not reported; code L2, [docs, code] and schema L2 are; test_required false is not."""
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            store = make_store(tmp / "store", {
                "ZZ-1-parent": {"level": "L1"},
                "ZZ-2-docs": {"change_target": "docs"},
                "ZZ-3-prompt": {"change_target": "prompt"},
                "ZZ-4-code": {},
                "ZZ-5-list": {"change_target": ["docs", "code"]},
                "ZZ-6-schema": {"change_target": "schema"},
                "ZZ-7-notreq": {"test_required": False},
                "ZZ-8-config": {"change_target": "config"},
                "ZZ-9-l3": {"level": "L3"},
            })
            suite = tmp / "suite"
            c.write_test(suite, "unrelated", None, body=c.PASS_BODY)
            res = run(suite, store)
            out = c.combined(res)
            for reported in ("ZZ-4-code", "ZZ-5-list", "ZZ-6-schema", "ZZ-9-l3"):
                self.assertTrue(c.lines_naming(res, reported), out)
            for quiet in ("ZZ-1-parent", "ZZ-2-docs", "ZZ-3-prompt", "ZZ-7-notreq", "ZZ-8-config"):
                self.assertEqual(c.lines_naming(res, quiet), [], out)
            self.assertEqual(res.returncode, 1, out)

    def test_ci_step_runs_the_check_without_report_only(self):
        # covers: TQ-100c-3
        # angle: reachability
        """The real ci.yml step drops --report-only; the CLI exits 1 on a dangling tag and still honours --report-only."""
        wf = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
        steps = [
            s for job in wf["jobs"].values() for s in job.get("steps", [])
            if "linkage_integrity_check" in str(s.get("run", ""))
        ]
        self.assertEqual(len(steps), 1, steps)
        self.assertNotIn("--report-only", steps[0]["run"])
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            store = make_store(tmp / "store", {"ZZ-10-ok": {"change_target": "docs"}})
            suite = tmp / "suite"
            c.write_test(suite, "dangling", "ZZ-no-such-ac", body=c.PASS_BODY)
            blocked = run(suite, store)
            self.assertEqual(blocked.returncode, 1, c.combined(blocked))
            self.assertTrue(c.lines_naming(blocked, "ZZ-no-such-ac"), c.combined(blocked))
            soft = run(suite, store, "--report-only")
            self.assertEqual(soft.returncode, 0, c.combined(soft))
            self.assertTrue(c.lines_naming(soft, "ZZ-no-such-ac"), c.combined(soft))

    def test_baseline_lets_listed_debt_pass_and_blocks_new_debt(self):
        # covers: TQ-100c-3
        # angle: discrimination
        """Two untested done code L2s, one listed: exit 1 naming only the unlisted; both listed: exit 0, both printed."""
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            store = make_store(tmp / "store", {"ZZ-20-listed": {}, "ZZ-21-new": {}})
            suite = tmp / "suite"
            c.write_test(suite, "unrelated", None, body=c.PASS_BODY)
            one = write_baseline(tmp / "b1.json", ["ZZ-20-listed"])
            res = run(suite, store, "--baseline", str(one))
            self.assertEqual(res.returncode, 1, c.combined(res))
            failing = [ln for ln in c.combined(res).splitlines() if "ZZ-21-new" in ln]
            self.assertTrue(failing, c.combined(res))
            both = write_baseline(tmp / "b2.json", ["ZZ-20-listed", "ZZ-21-new"])
            ok = run(suite, store, "--baseline", str(both))
            self.assertEqual(ok.returncode, 0, c.combined(ok))
            self.assertTrue(c.lines_naming(ok, "ZZ-20-listed"), c.combined(ok))
            self.assertTrue(c.lines_naming(ok, "ZZ-21-new"), c.combined(ok))

    def test_baseline_entry_that_gained_a_test_must_be_removed(self):
        # covers: TQ-100c-3
        # angle: failure
        """A baseline entry whose AC now has a covering test exits 1 with a message naming the entry to remove."""
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            store = make_store(tmp / "store", {"ZZ-30-gained": {}, "ZZ-31-still": {}})
            suite = tmp / "suite"
            c.write_test(suite, "covering", "ZZ-30-gained", body=c.PASS_BODY)
            base = write_baseline(tmp / "b.json", ["ZZ-30-gained", "ZZ-31-still"])
            res = run(suite, store, "--baseline", str(base))
            self.assertEqual(res.returncode, 1, c.combined(res))
            named = c.lines_naming(res, "ZZ-30-gained")
            self.assertTrue([ln for ln in named if "remove" in ln.lower()], c.combined(res))
            shrunk = write_baseline(tmp / "b2.json", ["ZZ-31-still"])
            ok = run(suite, store, "--baseline", str(shrunk))
            self.assertEqual(ok.returncode, 0, c.combined(ok))

    def test_real_tree_passes_the_blocking_check(self):
        # covers: TQ-100c-3
        # angle: real_artifact
        """The repo's own test tree, AC store and committed baseline exit 0."""
        baseline = REPO_ROOT / "config" / "linkage_integrity_baseline.json"
        self.assertTrue(baseline.is_file(), "config/linkage_integrity_baseline.json must be committed")
        data = json.loads(baseline.read_text(encoding="utf-8"))
        self.assertEqual(data["ids"], sorted(data["ids"]))
        self.assertTrue(data["comment"])
        res = subprocess.run(
            [sys.executable, "-m", "scripts.ac_store.linkage_integrity_check",
             "--test-root", ".", "--ac-store-root", "docs/acceptance-criteria",
             "--baseline", "config/linkage_integrity_baseline.json"],
            capture_output=True, text=True, timeout=900, cwd=str(REPO_ROOT),
        )
        self.assertEqual(res.returncode, 0, c.combined(res)[-3000:])
