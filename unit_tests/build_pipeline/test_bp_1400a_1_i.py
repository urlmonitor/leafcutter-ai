"""Tests for BP-1400a-1-i: a web-app TypeScript type error fails the build/type-check check.

The check (BP-1400a-1) runs ``next build``, whose type-check is the web app's own
TypeScript compiler run against the web app's own tsconfig.json. These tests run
that compiler, from leafcutter-web/node_modules, against a throwaway web-app
component that assigns a string to a ``number``: the compiler must exit non-zero
and name the error. The same component with the type fixed must compile clean,
so the red result is caused by the type error and nothing else.

The fixture lives in a temporary directory whose tsconfig.json extends the real
leafcutter-web/tsconfig.json, so nothing is ever written into the web app and
the deliberate error can never become a standing build break.

DECISION HISTORY
- 2026-12-21 [ac/bp-1400-web-ci-gate]: Created. ``tsc`` stands in for the full
  ``next build`` (minutes per run) because it is the step of the build that the
  type error fails; the structural tie to ``next build`` is in test_bp_1400a_1.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import _web_ci_jobs as ci

BROKEN_COMPONENT = """\
const retryCount: number = "three";

export default function RetryBanner() {
  return <p>Retries left: {retryCount}</p>;
}
"""
FIXED_COMPONENT = BROKEN_COMPONENT.replace('"three"', "3")


def _type_check(tmp_path: Path, source: str) -> subprocess.CompletedProcess:
    """Type-check *source* as a web-app component with the web app's compiler and config."""
    (tmp_path / "retry-banner.tsx").write_text(source, encoding="utf-8")
    config = {
        "extends": str(ci.WEB_ROOT / "tsconfig.json"),
        "compilerOptions": {
            "noEmit": True,
            "incremental": False,
            "typeRoots": [str(ci.WEB_ROOT / "node_modules" / "@types")],
        },
        "include": ["retry-banner.tsx"],
    }
    (tmp_path / "tsconfig.json").write_text(json.dumps(config), encoding="utf-8")
    return subprocess.run(
        [str(ci.web_bin("tsc")), "-p", str(tmp_path / "tsconfig.json")],
        cwd=ci.WEB_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def test_a_type_error_in_a_web_app_file_fails_the_type_check(tmp_path: Path) -> None:
    # covers: BP-1400a-1-i
    """A wrong-typed assignment makes the type-check exit non-zero and name the error."""
    completed = _type_check(tmp_path, BROKEN_COMPONENT)
    assert completed.returncode != 0, completed.stdout
    assert "retry-banner.tsx" in completed.stdout
    assert "TS2322" in completed.stdout, completed.stdout


def test_the_same_file_without_the_type_error_passes(tmp_path: Path) -> None:
    # covers: BP-1400a-1-i
    """The clean baseline compiles, so the failure above is the type error alone."""
    completed = _type_check(tmp_path, FIXED_COMPONENT)
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_the_check_that_must_fail_is_the_blocking_next_build_step() -> None:
    # covers: BP-1400a-1-i
    """The red result reaches the pull request: the check's build step is next build, unmasked."""
    _, job = ci.find_job(ci.load_jobs(), "next build")
    assert job is not None, "the BP-1400a-1 build/type-check job is missing from ci.yml"
    build_step = ci.steps_running(job, "next build")[0]
    assert build_step.get("working-directory") == ci.WEB_DIR
    assert "continue-on-error" not in job
    assert "continue-on-error" not in build_step
