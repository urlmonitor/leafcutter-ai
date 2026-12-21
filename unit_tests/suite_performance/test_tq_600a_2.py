"""TQ-600a-2: a test that alters the package keeps a copy of its own.

Behavioural tests over a tiny child pytest session (subprocess) that loads the
real ``shared_reference_layout`` plugin. The expensive repository copy and the
build.py subprocess are stubbed inside the child (the same stub shape as
test_tq_600a_2_i.py), so each case runs in seconds rather than minutes.

Covered here: the mis-routing detector (a declared mutator handed the shared
layout fails the run and is named by node id), its negative control, one
private root per mutator, and routing by declaration rather than file name.

Verdict preservation (TestVerdictPreservation) runs the REAL mutating
test_bp_900g_8* tests, each declared a mutator that requests the layout, with
and without the plugin, and compares outcome, named reason and run exit status.
The tests never declared themselves or requested the layout, so the earlier
whole-file comparison never routed one and could not see a routing break.
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_WORKTREE_ROOT = Path(__file__).resolve().parents[2]

_STUB_PLUGIN = '''
import os
import shutil
import subprocess
from pathlib import Path

import scripts.suite_performance.pytest_shared_reference_layout as plugin


def _copytree(src, dst, *a, **kw):
    (Path(dst) / "scripts").mkdir(parents=True)


def _run(cmd, *a, **kw):
    (Path(kw["cwd"]) / ".build_manifest.json").write_text("{}")
    return subprocess.CompletedProcess(cmd, 0, "", "")


shutil.copytree = _copytree
plugin.subprocess.run = _run
plugin.get_or_produce_shared_layout = lambda: Path(os.environ["STUB_SHARED_ROOT"])

if os.environ.get("STUB_MODE") == "misroute":
    # Simulates a future regression in the selector: everything is "reader".
    plugin._select_route = lambda node: "reader"
'''

_CONSUMER = '''
import os
import pytest


{marker}
def test_{name}(shared_reference_layout):
    with open(os.environ["RECORD"], "a") as fh:
        fh.write(f"{name}|{{shared_reference_layout}}\\n")
'''

_MUTATOR = "@pytest.mark.shared_layout_mutator"
_READER = "@pytest.mark.shared_layout_reader"


def _consumer(name: str, marker: str) -> str:
    return _CONSUMER.format(name=name, marker=marker)


class _ChildSessionCase(unittest.TestCase):
    """Runs a child pytest session over generated consumer test files."""

    def _run_child(self, files: dict[str, str], mode: str = "ok"):
        tmp = Path(tempfile.mkdtemp(prefix="tq600a2-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        shared = tmp / "shared_root"
        shared.mkdir()
        proj = tmp / "proj"
        proj.mkdir()
        (proj / "stub_plugin.py").write_text(_STUB_PLUGIN)
        (proj / "pytest.ini").write_text(
            "[pytest]\nmarkers =\n    shared_layout_reader\n    shared_layout_mutator\n"
        )
        for filename, source in files.items():
            (proj / filename).write_text(source)
        record = tmp / "record.txt"
        env = dict(os.environ)
        env.update(
            RECORD=str(record),
            STUB_MODE=mode,
            STUB_SHARED_ROOT=str(shared),
            PYTHONPATH=os.pathsep.join([str(_WORKTREE_ROOT), str(proj)]),
            PYTEST_ADDOPTS="",
        )
        env.pop("LEAFCUTTER_SHARED_LAYOUT_ROUTING_LOG", None)
        cmd = [
            sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
            "-p", "scripts.suite_performance.pytest_shared_reference_layout",
            "-p", "stub_plugin", "-q",
            "--rootdir", str(proj), "-c", str(proj / "pytest.ini"),
            *(str(proj / name) for name in files),
        ]
        res = subprocess.run(
            cmd, cwd=str(proj), env=env, capture_output=True, text=True, timeout=120
        )
        roots = {}
        if record.exists():
            for line in record.read_text().splitlines():
                name, root = line.split("|", 1)
                roots[name] = root
        return res, roots, str(shared)


class TestMisroutingDetector(_ChildSessionCase):
    def test_a_mutator_routed_to_the_shared_layout_is_named_and_fails_the_run(self):
        # covers: TQ-600a-2
        # angle: failure
        res, roots, shared = self._run_child(
            {"test_secret_mutator.py": _consumer("secret_mutator", _MUTATOR)},
            mode="misroute",
        )
        output = res.stdout + res.stderr
        self.assertEqual(roots.get("secret_mutator"), shared, "fault injection did not misroute")
        self.assertNotEqual(res.returncode, 0, f"misroute did not fail the run:\n{output}")
        self.assertIn(
            "MISROUTED MUTATOR test_secret_mutator.py::test_secret_mutator", output
        )

    def test_a_correctly_routed_run_is_not_failed_by_the_detector(self):
        # covers: TQ-600a-2
        # angle: discrimination
        # Negative control: a reader on the shared layout and a mutator on its
        # own copy must pass untouched.
        res, roots, shared = self._run_child(
            {
                "test_reader.py": _consumer("reader", _READER),
                "test_mutator.py": _consumer("mutator", _MUTATOR),
            }
        )
        output = res.stdout + res.stderr
        self.assertEqual(res.returncode, 0, output)
        self.assertNotIn("MISROUTED", output)
        self.assertEqual(roots["reader"], shared)
        self.assertNotEqual(roots["mutator"], shared)


class TestMutatorIsolation(_ChildSessionCase):
    def test_each_mutating_test_receives_a_copy_no_other_test_is_given(self):
        # covers: TQ-600a-2
        # angle: criterion
        names = ("alpha", "beta", "gamma")
        files = {f"test_m_{n}.py": _consumer(f"m_{n}", _MUTATOR) for n in names}
        files["test_reader.py"] = _consumer("reader", _READER)
        res, roots, shared = self._run_child(files)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        mutator_roots = [roots[f"m_{n}"] for n in names]
        self.assertEqual(len(set(mutator_roots)), len(names), mutator_roots)
        self.assertNotIn(shared, mutator_roots)
        self.assertEqual(roots["reader"], shared)

    def test_routing_is_decided_by_the_declaration_not_by_file_name(self):
        # covers: TQ-600a-2
        # angle: boundary
        res, roots, shared = self._run_child(
            {
                "test_bp_900g_8_named_reader.py": _consumer("named_reader", _READER),
                "test_ordinary_mutator.py": _consumer("ordinary_mutator", _MUTATOR),
            }
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(roots["named_reader"], shared)
        self.assertNotEqual(roots["ordinary_mutator"], shared)


class TestRoutingFiguresReportedSeparately(_ChildSessionCase):
    def test_the_run_reports_declared_mutators_and_undeclared_as_two_figures(self):
        # covers: TQ-600a-2
        # angle: criterion
        files = {
            "test_m_one.py": _consumer("m_one", _MUTATOR),
            "test_m_two.py": _consumer("m_two", _MUTATOR),
            "test_undeclared.py": _consumer("undeclared", ""),
            "test_reader.py": _consumer("reader", _READER),
        }
        res, _roots, _shared = self._run_child(files)
        output = res.stdout + res.stderr
        self.assertEqual(res.returncode, 0, output)
        self.assertIn("shared-layout-routing: declared_mutators=2 undeclared=1", output)
        self.assertNotIn("unshared_routed", output)


_PLUGIN_MODULE = "scripts.suite_performance.pytest_shared_reference_layout"
_OUTCOMES = ("PASSED", "FAILED", "ERROR", "SKIPPED", "XFAIL", "XPASS")
# A test alters the package iff it builds a scratch copy of it with one of these.
_PACKAGE_COPY_HELPERS = frozenset({"build_synthetic_full_package", "_copy_package_tree"})

# Loaded into both arms. Every real test becomes a DECLARED mutator; in the plugin
# arm it also requests the layout, so the real routing and the real mis-routing
# detector decide what it is handed. Only the layout's production is stubbed: the
# selected tests deploy scratch copies they build themselves under tmp_path and
# never read the handed path, so its contents cannot reach their verdict, while
# skipping it saves one real ~60s deploy per mutator.
_DECLARE_PLUGIN = '''
import json
import os
from pathlib import Path

import pytest


def pytest_collection_modifyitems(items):
    for item in items:
        item.add_marker(pytest.mark.shared_layout_mutator)


if os.environ["TQ600A2_ARM"] == "plugin":
    import scripts.suite_performance.pytest_shared_reference_layout as plugin

    def _empty_layout(staging_parent):
        (staging_parent / "layout").mkdir()
        return staging_parent / "layout"

    plugin._build_private_copy = _empty_layout
    plugin.get_or_produce_shared_layout = lambda: Path(os.environ["TQ600A2_SHARED_ROOT"])

    @pytest.fixture(autouse=True)
    def _tq600a2_routed(request):
        root = request.getfixturevalue("shared_reference_layout")
        with open(os.environ["TQ600A2_RECORD"], "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"nodeid": request.node.nodeid, "root": str(root)}) + "\\n")
'''


def _mutating_cases() -> list[str]:
    """Node ids of the test_bp_900g_8* tests that alter the package and deploy it.

    The AC's population: a test that builds a scratch package copy (and then runs
    build.py on it). The rest never alter the package -- unit checks on the real
    tree and two deploys of the UNMODIFIED source -- so they are not mutators.
    """
    cases = []
    for path in sorted((_WORKTREE_ROOT / "unit_tests").glob("test_bp_900g_8*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in tree.body:
            if not (isinstance(fn, ast.FunctionDef) and fn.name.startswith("test_")):
                continue
            names = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
            if names & _PACKAGE_COPY_HELPERS:
                cases.append(f"unit_tests/{path.name}::{fn.name}")
    return cases


class TestVerdictPreservation(unittest.TestCase):
    """Each real mutating test, run alone in its own child session, with and without
    the plugin; all child sessions run concurrently (each is ~10-80s of real deploys).
    """

    def _job(self, tmp: Path, arm: str, nodeid: str, index: int) -> tuple:
        record = tmp / f"record-{arm}-{index}.jsonl"
        env = {
            **os.environ, "PYTEST_ADDOPTS": "", "TQ600A2_ARM": arm,
            "TQ600A2_RECORD": str(record), "TQ600A2_SHARED_ROOT": str(tmp / "shared_root"),
            "PYTHONPATH": os.pathsep.join([str(tmp), os.environ.get("PYTHONPATH", "")]),
        }
        env.pop("LEAFCUTTER_SHARED_LAYOUT_ROUTING_LOG", None)
        cmd = [
            sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-rA",
            "--tb=line", "-m", "manual or not manual", "-p", "tq600a2_declare", nodeid,
        ]
        if arm == "baseline":
            cmd[5:5] = ["-p", f"no:{_PLUGIN_MODULE}"]
        res = subprocess.run(
            cmd, cwd=str(_WORKTREE_ROOT), env=env, capture_output=True, text=True, timeout=900
        )
        verdicts = {}
        for line in res.stdout.splitlines():
            head, _, rest = line.partition(" ")
            if head in _OUTCOMES:
                node, _, reason = rest.partition(" - ")
                verdicts[node] = (head, reason)
        lines = record.read_text().splitlines() if record.exists() else []
        return res.returncode, verdicts, [json.loads(x) for x in lines], res.stdout + res.stderr

    def test_each_mutating_test_reaches_the_same_verdict_for_the_same_named_reason(self):
        # covers: TQ-600a-2
        # angle: real_artifact
        """Every mutating test keeps its outcome and its named reason under the plugin,
        is never handed the shared root, and the run is never failed by the routing.

        A PASSED test is one whose provoked deploy failed for the reason it asserts;
        a non-pass carries its reason text, which must match across the two arms.
        """
        cases = _mutating_cases()
        self.assertGreaterEqual(len(cases), 9, cases)
        tmp = Path(tempfile.mkdtemp(prefix="tq600a2-verdict-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "shared_root").mkdir()
        (tmp / "tq600a2_declare.py").write_text(_DECLARE_PLUGIN)
        # Longest file (_ii, ~200s of deploys) first, so the pool's tail is short.
        jobs = [(arm, n, i) for i, n in enumerate(sorted(cases, reverse=True))
                for arm in ("plugin", "baseline")]
        with ThreadPoolExecutor(max_workers=min(len(jobs), os.cpu_count() or 2)) as pool:
            results = list(pool.map(lambda j: self._job(tmp, *j), jobs))
        shared, roots = str(tmp / "shared_root"), []
        for nodeid in cases:
            (p_code, p_verdicts, p_rec, p_out), (b_code, b_verdicts, _, b_out) = [
                r for (_, n, _), r in zip(jobs, results) if n == nodeid
            ]
            self.assertEqual(list(b_verdicts), [nodeid], f"baseline did not run it:\n{b_out[-3000:]}")
            self.assertEqual(p_verdicts, b_verdicts, f"verdict changed:\n{p_out[-3000:]}")
            self.assertEqual(p_verdicts[nodeid][0], "PASSED", p_out[-3000:])
            self.assertNotIn("shared-layout-routing:", b_out, "baseline arm loaded the plugin")
            self.assertIn("shared-layout-routing: declared_mutators=1 undeclared=0", p_out)
            self.assertNotIn("MISROUTED", p_out)
            self.assertEqual((p_code, b_code), (0, 0), f"run verdict changed:\n{p_out[-3000:]}")
            self.assertEqual([r["nodeid"] for r in p_rec], [nodeid], "layout not routed")
            self.assertNotEqual(p_rec[0]["root"], shared, f"{nodeid} was handed the shared root")
            roots.append(p_rec[0]["root"])
        self.assertEqual(len(set(roots)), len(roots), roots)


if __name__ == "__main__":
    unittest.main()
