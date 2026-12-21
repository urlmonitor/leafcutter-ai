"""Tests for BP-1400b-1-i: an unescaped entity in web-app markup fails the style check.

The real incident: a raw apostrophe rendered in JSX (the
react/no-unescaped-entities rule) shipped to users while every check passed,
because no web-app style check ran. The style check (BP-1400b-1) runs
``next lint``, which is ESLint with the web app's own .eslintrc.json. These tests
run that ESLint, from leafcutter-web/node_modules and from inside leafcutter-web/,
over a web-app component that contains the raw apostrophe. The source is passed
on standard input under a file name inside app/, so ESLint resolves the same
config next lint does while nothing is ever written into the web app.

ESLint must exit non-zero and name react/no-unescaped-entities. The same
component with the apostrophe escaped must lint clean, so the red result is the
violation and nothing else. That also proves the rule is enabled in the
project's config and not overridden off.

DECISION HISTORY
- 2026-12-21 [ac/bp-1400-web-ci-gate]: Created.
"""
from __future__ import annotations

import subprocess

from . import _web_ci_jobs as ci

VIRTUAL_PATH = ci.WEB_ROOT / "app" / "bp-1400b-1-i-fixture" / "page.tsx"
RAW_APOSTROPHE = """\
export default function StatusBanner() {
  return <p>Don't ship this</p>;
}
"""
ESCAPED_APOSTROPHE = RAW_APOSTROPHE.replace("Don't", "Don&apos;t")


def _lint(source: str) -> subprocess.CompletedProcess:
    """Lint *source* as a web-app page with the web app's ESLint, config and warning limit."""
    return subprocess.run(
        [
            str(ci.web_bin("eslint")),
            "--max-warnings",
            "0",
            "--stdin",
            "--stdin-filename",
            str(VIRTUAL_PATH),
        ],
        cwd=ci.WEB_ROOT,
        input=source,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def test_a_raw_apostrophe_in_markup_fails_the_style_check_and_names_the_rule() -> None:
    # covers: BP-1400b-1-i
    """The unescaped entity is reported as react/no-unescaped-entities and the lint exits non-zero."""
    completed = _lint(RAW_APOSTROPHE)
    assert completed.returncode != 0, completed.stdout
    assert "react/no-unescaped-entities" in completed.stdout, completed.stdout


def test_the_same_markup_with_the_entity_escaped_passes() -> None:
    # covers: BP-1400b-1-i
    """The clean baseline lints green, so the failure above is the violation alone."""
    completed = _lint(ESCAPED_APOSTROPHE)
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_the_check_that_must_fail_is_the_blocking_next_lint_step() -> None:
    # covers: BP-1400b-1-i
    """The red result reaches the pull request: the style check lints with the same limit, unmasked."""
    _, job = ci.find_job(ci.load_jobs(), "next lint")
    assert job is not None, "the BP-1400b-1 style job is missing from ci.yml"
    lint_step = ci.steps_running(job, "next lint")[0]
    assert lint_step.get("working-directory") == ci.WEB_DIR
    assert "--max-warnings 0" in str(lint_step["run"])
    assert "continue-on-error" not in job
    assert "continue-on-error" not in lint_step
