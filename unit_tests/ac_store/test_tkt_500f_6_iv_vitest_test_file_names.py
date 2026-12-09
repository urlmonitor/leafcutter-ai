"""
MODULE: unit_tests/ac_store/test_tkt_500f_6_iv_vitest_test_file_names.py
GOAL: A generated ticket names a TypeScript test file for a vitest / playwright
    test_spec entry -- ``.spec.tsx`` for a rendered test, ``.spec.ts`` for a unit
    or browser test -- and keeps ``test_<slug>.py`` for Python frameworks.

AC: docs/acceptance-criteria/ticket-creation/TKT-500-single-source/TKT-500f-6-iv.yaml

REAL ARTIFACTS: the real generator section builder
(``_gtfa_tests_section._build_test_requirements_section``) and its YAML block,
parsed back with yaml.safe_load.

BEFORE THE FIX: every entry got ``<target_dir>/test_<slug>.py`` whatever its
framework, so test-writer was told to write a Python file for a vitest test.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT / "scripts" / "ac_store"))

import _gtfa_tests_section as section  # noqa: E402

AC_ID = "EXP-200b-1"
_BLOCK_RE = re.compile(r"```yaml\n(.*?)```", re.DOTALL)


def _files(*entries: dict) -> dict[str, str]:
    """``{name: file}`` of the generated Test Requirements block for *entries*."""
    ac = {"id": AC_ID, "test_spec": [{"target_dir": "site/app/__tests__/", **e} for e in entries]}
    match = _BLOCK_RE.search(section._build_test_requirements_section(ac, AC_ID))
    assert match is not None, "the generated section carries no ```yaml Test Requirements block"
    return {t["name"]: t["file"] for t in yaml.safe_load(match.group(1))["tests"]}


def test_vitest_entries_get_spec_files_by_declared_type():
    # covers: TKT-500f-6-iv
    # angle: criterion
    # must_catch: the file name built as test_<slug>.py regardless of the entry's framework
    files = _files(
        {"name": "test_rendered", "framework": "vitest", "type": "component"},
        {"name": "test_behaviour", "framework": "vitest", "type": "behavioral"},
        {"name": "test_untyped", "framework": "vitest"},
        {"name": "test_pure_logic", "framework": "vitest", "type": "unit"},
        {"name": "test_browser", "framework": "playwright", "type": "e2e"},
    )
    assert files["test_rendered"] == "site/app/__tests__/exp_200b_1.spec.tsx", files
    assert files["test_behaviour"] == "site/app/__tests__/exp_200b_1.spec.tsx", files
    assert files["test_untyped"] == "site/app/__tests__/exp_200b_1.spec.tsx", files
    assert files["test_pure_logic"] == "site/app/__tests__/exp_200b_1.spec.ts", files
    assert files["test_browser"] == "site/app/__tests__/exp_200b_1.spec.ts", files


def test_python_frameworks_and_explicit_files_are_unchanged():
    # covers: TKT-500f-6-iv
    # angle: boundary
    # must_catch: every entry switched to a .spec file, or an explicit .ts/.py target_dir rewritten
    files = _files(
        {"name": "test_py", "framework": "pytest"},
        {"name": "test_default"},
        {"name": "test_explicit_ts", "framework": "vitest", "target_dir": "site/lib/a.test.ts"},
        {"name": "test_explicit_py", "target_dir": "unit_tests/test_x.py"},
    )
    assert files["test_py"] == "site/app/__tests__/test_exp_200b_1.py", files
    assert files["test_default"] == "site/app/__tests__/test_exp_200b_1.py", files
    assert files["test_explicit_ts"] == "site/lib/a.test.ts", files
    assert files["test_explicit_py"] == "unit_tests/test_x.py", files
