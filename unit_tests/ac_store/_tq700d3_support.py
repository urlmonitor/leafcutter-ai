"""Shared support for the TQ-700d-3 / -i / -ii tests: a private workspace with a prepared copy.

The workspace is made the way a real one is: the package source is copied (templates/, scripts/,
config/) into ``<base>/leafcutter-ai`` and the real ``build.py`` deploys it into ``<base>`` (so the
prepared copy is ``<base>/.leafcutter``). Two source files that exist only for these tests,
``templates/scripts/fx_mod.py`` and ``templates/scripts/fx_shadow.py``, are added to the source
BEFORE the build, so the build itself produces their prepared counterparts. The build runs once per
process; every test gets its own copy of the finished workspace, so a test may change source,
prepared copy or build script freely (``shared_layout_mutator``, TQ-600a).

Contract the tests pin for the step (``run_tests.py``) that the coder must build:

* ``--refresh-layout`` on the command line asks the step to rebuild the workspace's own prepared
  copy when it is stale; without it a stale copy is refused.
* the answer carries ``layout`` (fresh | rebuilt | refused), ``prepared_copy`` (an absolute
  directory that holds the prepared ``scripts/`` or None) and, on refusal, ``stale_sources``
  (repo-relative source paths, here ``templates/scripts/fx_mod.py``).

Nothing here imports the step.
"""

from __future__ import annotations

import atexit
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700g1_support as S  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
_SYNTHETIC_HELPER = REPO_ROOT / "unit_tests" / "build_guards" / "test_bp_100k_2.py"
BUILD_TIMEOUT = 600
REFRESH_FLAG = "--refresh-layout"

FX_MOD_REL = "templates/scripts/fx_mod.py"
FX_SHADOW_REL = "templates/scripts/fx_shadow.py"
FX_MOD_ORIGINAL = "def value():\n    return 1\n"
FX_MOD_CHANGED = "def value():\n    return 2\n"
FX_SHADOW_SOURCE = 'def where():\n    return "canonical"\n'

TEST_ORIG = (
    "from pathlib import Path\n\n"
    "import fx_mod\n\n\n"
    "def test_fx_original():\n"
    "    Path(__file__).with_name('ran_orig.txt').write_text('ran', encoding='utf-8')\n"
    "    assert fx_mod.value() == 1\n"
)
TEST_NEW = (
    "from pathlib import Path\n\n"
    "import fx_mod\n\n\n"
    "def test_fx_value():\n"
    "    Path(__file__).with_name('ran_new.txt').write_text('ran', encoding='utf-8')\n"
    "    assert fx_mod.value() == 2\n"
)
TEST_SHADOW = (
    "from pathlib import Path\n\n"
    "import fx_shadow\n\n\n"
    "def test_shadow_canonical():\n"
    "    Path(__file__).with_name('ran_shadow.txt').write_text('ran', encoding='utf-8')\n"
    "    assert fx_shadow.where() == 'canonical'\n"
)
FXTESTS = {"test_fx_orig.py": TEST_ORIG, "test_fx_new.py": TEST_NEW, "test_shadow.py": TEST_SHADOW}
ORIG_REL, NEW_REL, SHADOW_REL = ("fxtests/test_fx_orig.py", "fxtests/test_fx_new.py",
                                 "fxtests/test_shadow.py")
BOOM_MARKER = "REFRESH-BOOM-MARKER: deliberate build failure"
BOOM_BUILD = f"import sys\n\nsys.stderr.write({BOOM_MARKER!r} + '\\n')\nsys.exit(7)\n"

_state: dict[str, Path] = {}


def _synthetic_package_builder():
    """``_build_synthetic_full_package`` from the build-guard tests, loaded by file path."""
    spec = importlib.util.spec_from_file_location("_tq700d3_synthetic_helper", _SYNTHETIC_HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module._build_synthetic_full_package


def _produce_base() -> Path:
    """Build the base workspace once: package copy + fx sources + real build + fxtests project."""
    base = Path(tempfile.mkdtemp(prefix="tq700d3_base_"))
    atexit.register(shutil.rmtree, base, ignore_errors=True)
    pkg = _synthetic_package_builder()(base)
    scripts = pkg / "templates" / "scripts"
    (scripts / "fx_mod.py").write_text(FX_MOD_ORIGINAL, encoding="utf-8")
    (scripts / "fx_shadow.py").write_text(FX_SHADOW_SOURCE, encoding="utf-8")
    proc = subprocess.run([sys.executable, str(pkg / "scripts" / "build.py"), "--target-dir",
                           str(base)], capture_output=True, text=True, timeout=BUILD_TIMEOUT,
                          cwd=str(pkg), check=False)
    assert proc.returncode == 0, f"private build failed:\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}"
    prepared = base / ".leafcutter" / "scripts"
    assert (prepared / "fx_mod.py").is_file(), "the build did not deploy templates/scripts/fx_mod.py"
    assert (prepared / "fx_shadow.py").is_file(), "the build did not deploy fx_shadow.py"
    tests = base / "fxtests"
    tests.mkdir()
    (tests / "pytest.ini").write_text("[pytest]\npythonpath = ../.leafcutter/scripts\n",
                                      encoding="utf-8")
    for name, body in FXTESTS.items():
        (tests / name).write_text(body, encoding="utf-8")
    (base / ".git").mkdir(exist_ok=True)
    return base


def base_workspace() -> Path:
    """The once-per-process finished workspace (read it, never change it)."""
    if "base" not in _state:
        _state["base"] = _produce_base()
    return _state["base"]


def private_workspace(tmp_path: Path) -> Path:
    """A fresh copy of the finished workspace for one test."""
    target = tmp_path / "ws"
    shutil.copytree(base_workspace(), target, symlinks=True)
    return target.resolve()


def pkg_root(ws: Path) -> Path:
    return ws / "leafcutter-ai"


def prepared_file(ws: Path, name: str) -> Path:
    return ws / ".leafcutter" / "scripts" / name


def source_file(ws: Path, rel: str) -> Path:
    return pkg_root(ws) / rel


def change_source_keeping_old_time(ws: Path) -> None:
    """Change fx_mod's SOURCE to return 2 after the copy was prepared.

    The text keeps its byte length and the file gets a modification time far in the past, so a
    check that judges staleness by time or size sees nothing; only the content differs.
    """
    path = source_file(ws, FX_MOD_REL)
    assert path.read_text(encoding="utf-8") == FX_MOD_ORIGINAL
    assert len(FX_MOD_CHANGED) == len(FX_MOD_ORIGINAL)
    path.write_text(FX_MOD_CHANGED, encoding="utf-8")
    os.utime(path, (1_000_000_000, 1_000_000_000))


def shift_every_modification_time(ws: Path) -> None:
    """Give the sources of the standalone scripts newer and older times than their copies."""
    now = prepared_file(ws, "fx_mod.py").stat().st_mtime
    for index, path in enumerate(sorted((pkg_root(ws) / "templates" / "scripts").glob("*.py"))):
        stamp = now + 86_400 if index % 2 == 0 else 1_000_000_000
        os.utime(path, (stamp, stamp))
    for index, path in enumerate(sorted((ws / ".leafcutter" / "scripts").glob("fx_*.py"))):
        stamp = now - 86_400 if index % 2 == 0 else now + 86_400
        os.utime(path, (stamp, stamp))


def break_build(ws: Path) -> None:
    """Make the workspace's own build script fail with a known verbatim message."""
    (pkg_root(ws) / "scripts" / "build.py").write_text(BOOM_BUILD, encoding="utf-8")


def make_shadowing_copy(ws: Path) -> Path:
    """Only the PREPARED fx_shadow.py differs from its source; importing it leaves a marker file."""
    marker = ws / "fxtests" / "stale_copy_imported.txt"
    path = prepared_file(ws, "fx_shadow.py")
    path.write_text(FX_SHADOW_SOURCE + f"open({str(marker)!r}, 'w').write('imported')\n",
                    encoding="utf-8")
    return marker


def run_source_step(ws: Path, rel: str, *extra: str) -> subprocess.CompletedProcess:
    """Run the package's source step on the workspace (the step itself, as a command)."""
    script = REPO_ROOT / "scripts" / "ac_store" / "run_tests.py"
    return subprocess.run([sys.executable, str(script), *S.path_request(ws, rel, *extra)],
                          capture_output=True, text=True, timeout=BUILD_TIMEOUT, check=False)


def run_deployed_step(ws: Path, rel: str, *extra: str) -> subprocess.CompletedProcess:
    """Run the run_tests.py deployed INTO the workspace's own prepared copy, as a command."""
    script = ws / ".leafcutter" / "scripts" / "ac_store" / "run_tests.py"
    assert script.is_file(), f"deployed step is missing: {script}"
    return subprocess.run([sys.executable, str(script), *S.path_request(ws, rel, *extra)],
                          capture_output=True, text=True, timeout=BUILD_TIMEOUT, check=False)


def answer_of(proc: subprocess.CompletedProcess) -> dict:
    return S.one_object(proc)


def ran(ws: Path, name: str) -> bool:
    """Whether the fixture test left its sentinel file (it exists only if the test body ran)."""
    return (ws / "fxtests" / name).exists()


def without_tests(answer: dict) -> str:
    return json.dumps({k: v for k, v in answer.items() if k != "tests"})


def make_source_only_project(root: Path) -> Path:
    """A project with no prepared copy: its test imports ``src/fx_direct.py`` directly."""
    S.make_project(root, {"test_direct.py": (
        "import fx_direct\n\n\ndef test_direct():\n    assert fx_direct.value() == 1\n")},
        ini="[pytest]\npythonpath = src\n")
    (root / "src").mkdir()
    (root / "src" / "fx_direct.py").write_text(FX_MOD_ORIGINAL, encoding="utf-8")
    (root / ".git").mkdir(exist_ok=True)
    return root.resolve()
