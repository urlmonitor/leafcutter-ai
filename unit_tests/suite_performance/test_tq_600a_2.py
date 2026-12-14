"""TQ-600a-2: a test that alters the package keeps a copy of its own.

Behavioural tests over a tiny child pytest session (subprocess) that loads the
real ``shared_reference_layout`` plugin. The expensive repository copy and the
build.py subprocess are stubbed inside the child (the same stub shape as
test_tq_600a_2_i.py), so each case runs in seconds rather than minutes.

Covered here: the mis-routing detector (a declared mutator handed the shared
layout fails the run and is named by node id), its negative control, one
private root per mutator, and routing by declaration rather than file name.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
