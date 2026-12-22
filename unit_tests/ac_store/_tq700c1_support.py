"""Shared support for the TQ-700c-1 / TQ-700c-1-i tests of the shared test-run step.

Every test drives the DEPLOYED copy of ``run_tests.py`` from the shared reference layout as a
subprocess (TQ-600a), with the caller's ``AC_ENFORCE_STRICT`` set to a chosen value or removed.

The fixture project is the real masking situation: its ``pytest.ini`` loads the repository's own
enforcement plugin (``scripts.ac_store.pytest_ac_enforcement``) and its AC store holds one record,
``FX-100a-1``, written by ``yaml.safe_dump`` with ``work_status: todo``. Under a non-strict
environment that plugin turns a failing test covering ``FX-100a-1`` into an xfail.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
AC_ID = "FX-100a-1"
FAIL_MESSAGE = "FX-VERBATIM-ASSERTION-MESSAGE"
OBSERVED = "observed.txt"
UNSET = "<UNSET>"

PYTEST_INI = "[pytest]\naddopts = -p scripts.ac_store.pytest_ac_enforcement\n"

FAILING_AND_HOLDING = textwrap.dedent(f'''\
    def test_fails():
        # covers: {AC_ID}
        assert 1 == 2, "{FAIL_MESSAGE}"


    def test_holds():
        # covers: {AC_ID}
        assert 2 + 2 == 4
''')

BROKEN_SCRIPT = textwrap.dedent(f'''\
    import subprocess
    import sys


    def test_script_check_of_a_broken_script():
        # covers: {AC_ID}
        proc = subprocess.run([sys.executable, "-c", "def ("], capture_output=True, check=False)
        assert proc.returncode == 0, "BROKEN-SCRIPT-CHECK-FAILED"
''')

OBSERVER = textwrap.dedent(f'''\
    import os
    from pathlib import Path


    def test_observer():
        value = os.environ.get("AC_ENFORCE_STRICT")
        Path(__file__).with_name("{OBSERVED}").write_text(
            "{UNSET}" if value is None else value, encoding="utf-8")
''')

SET_ZERO = 'import os\nos.environ["AC_ENFORCE_STRICT"] = "0"\n'
SET_EMPTY = 'import os\nos.environ["AC_ENFORCE_STRICT"] = ""\n'
SET_UNSET = 'import os\nos.environ.pop("AC_ENFORCE_STRICT", None)\n'


def make_project(tmp_path: Path, *, observer: bool = False, broken_script: bool = False,
                 conftest: str | None = None) -> tuple[Path, Path]:
    """Write the masking fixture project; return ``(project_root, ac_store_dir)``.

    ``conftest`` (a project whose own configuration resets the strict value) is written at the
    project root so it is imported before any test body runs.
    """
    files = {"test_fx.py": FAILING_AND_HOLDING}
    if observer:
        files["test_observer.py"] = OBSERVER
    if broken_script:
        files["test_broken_script.py"] = BROKEN_SCRIPT
    root = S.make_project(tmp_path / "project", files, ini=PYTEST_INI)
    if conftest is not None:
        (root / "conftest.py").write_text(conftest, encoding="utf-8")
    store = tmp_path / "acs"
    store.mkdir()
    record = {"id": AC_ID, "status": "active", "work_status": "todo", "covered_by": []}
    (store / f"{AC_ID}.yaml").write_text(yaml.safe_dump(record), encoding="utf-8")
    return root, store


def caller_env(store: Path, strict: str | None) -> dict[str, str]:
    """The caller's environment: AC_ENFORCE_STRICT set to *strict*, or removed when None."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(REPO_ROOT), env.get("PYTHONPATH", "")) if p)
    env["LEAFCUTTER_AC_STORE_ROOT"] = str(store)
    if strict is None:
        env.pop("AC_ENFORCE_STRICT", None)
    else:
        env["AC_ENFORCE_STRICT"] = strict
    return env


def run_step(layout: Path, root: Path, store: Path, strict: str | None,
             extra: list[str] | None = None) -> subprocess.CompletedProcess:
    """Run the deployed step over the fixture's tests with the caller's strict value."""
    args = ["--test-root", str(root), "--paths", "tests", *(extra or [])]
    return subprocess.run(S.command(layout, args), capture_output=True, text=True, timeout=240,
                          env=caller_env(store, strict), check=False)


def bare_pytest(root: Path, store: Path) -> subprocess.CompletedProcess:
    """A plain pytest run of the fixture under a non-strict caller (what a masked run looks like)."""
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "tests"],
        capture_output=True, text=True, cwd=root, timeout=240, env=caller_env(store, None),
        check=False)


def by_function(answer: dict) -> dict[str, dict]:
    """The answer's per-test entries keyed by test function name."""
    return {t["function"]: t for t in answer["tests"]}


def observed(root: Path) -> str | None:
    """What the observer test saw in its own process, or None when it never ran."""
    path = root / "tests" / OBSERVED
    return path.read_text(encoding="utf-8") if path.exists() else None
