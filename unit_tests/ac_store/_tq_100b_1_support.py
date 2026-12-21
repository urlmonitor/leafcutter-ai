"""Support helpers for the TQ-100b-1 family tests (informational / enforced linkage).

Builds a synthetic AC store with the real YAML serializer, writes failing tests
tagged with a covers comment, and runs pytest as a subprocess through the
repository's own pytest.ini (the production entry point of the enforcement
plugin).  Tag lines are assembled by concatenation so that this file does not
itself carry a literal tag that a scanner could mistake for a real one.
"""

from __future__ import annotations

import itertools
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TAG = "# cov" + "ers: "

_COUNTING_CONFTEST = textwrap.dedent(
    """\
    import os
    from scripts.ac_store import test_enforcement as _te

    _orig = _te.build_ac_work_status_cache


    def _counting(root):
        with open(os.environ["TQ100B_READ_COUNT_FILE"], "a", encoding="utf-8") as fh:
            fh.write("read\\n")
        return _orig(root)


    _te.build_ac_work_status_cache = _counting
    """
)


def make_store(root: Path, statuses: dict[str, str]) -> Path:
    """Write one AC YAML per entry (id -> work_status) using yaml.safe_dump."""
    domain = root / "fake-domain"
    domain.mkdir(parents=True, exist_ok=True)
    for ac_id, work_status in statuses.items():
        record = {
            "id": ac_id,
            "title": f"Synthetic AC {ac_id}",
            "component": "fake-domain",
            "level": "L2",
            "status": "active",
            "work_status": work_status,
            "readiness": "approved",
            "priority": "medium",
            "criteria": "Synthetic criteria.\n",
        }
        (domain / f"{ac_id}.yaml").write_text(yaml.safe_dump(record), encoding="utf-8")
    return root


def write_failing_test(suite: Path, func: str, ac_id: str) -> Path:
    """Write test_<func>.py with one always-failing test tagged with *ac_id*."""
    path = suite / f"test_{func}.py"
    path.write_text(
        f"def test_{func}():\n    {TAG}{ac_id}\n    assert False, 'intentional'\n",
        encoding="utf-8",
    )
    return path


def write_counting_conftest(suite: Path) -> None:
    """Install a conftest that counts AC-store reads into TQ100B_READ_COUNT_FILE."""
    (suite / "conftest.py").write_text(_COUNTING_CONFTEST, encoding="utf-8")


def run_pytest(
    targets: list[Path],
    store: Path,
    extra_args: list[str] | None = None,
    extra_env: dict[str, str] | None = None,
    strict: bool = False,
) -> subprocess.CompletedProcess:
    """Run pytest in a subprocess with the repo pytest.ini and a synthetic store."""
    env = {k: v for k, v in os.environ.items() if k != "AC_ENFORCE_STRICT"}
    env["LEAFCUTTER_AC_STORE_ROOT"] = str(store)
    if strict:
        env["AC_ENFORCE_STRICT"] = "1"
    env.update(extra_env or {})
    cmd = [
        sys.executable, "-m", "pytest", *[str(t) for t in targets],
        "-v", "--tb=short", "--no-header", "-p", "no:cacheprovider",
        f"--rootdir={REPO_ROOT}", f"--config-file={REPO_ROOT / 'pytest.ini'}",
        *(extra_args or []),
    ]
    return subprocess.run(
        cmd, capture_output=True, text=True, timeout=120, env=env, cwd=str(REPO_ROOT)
    )


_RESULT_RE = re.compile(r"::(test_\w+) (PASSED|FAILED|XFAIL|XPASS|SKIPPED|ERROR)")


def outcomes(result: subprocess.CompletedProcess) -> dict[str, str]:
    """Map test name -> reported outcome parsed from verbose pytest output."""
    return dict(_RESULT_RE.findall(result.stdout))


def permutations(paths: list[Path], limit: int = 3) -> list[list[Path]]:
    """Distinct command-line orderings of *paths* (real ordering variation)."""
    return [list(p) for p in itertools.islice(itertools.permutations(paths), limit)]


def tempdir() -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory()


def records_json(path: Path, records: list[dict]) -> Path:
    path.write_text(json.dumps(records), encoding="utf-8")
    return path
