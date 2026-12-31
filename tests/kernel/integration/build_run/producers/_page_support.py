"""
MODULE: tests.kernel.integration.build_run.producers._page_support
GOAL: A build-run project whose requirement is a documentation page, the stand-in answers of its
    author, and a small repository for the page check alone.
BUSINESS CONTEXT: BO-3500e-3. The claim, the admission, the page check, the index, the done mark
    and the checks of the graph are the real ones; the model authors are stood in.
ARCHITECTURE: Not a test module. Built on tests.kernel.integration.build_run._support.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import yaml

from kernel.contracts.capability import Usage
from kernel.standalone_agent.families import build_authors
from kernel.standalone_agent.families.build_case import BuildCase, ProposedFile
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

REPOSITORY = Path(__file__).resolve().parents[5]
CHECK = REPOSITORY / "scripts" / "build_orchestration" / "page_check.py"
PAGE = "docs/how-to/x.md"
REFERENCE = "docs/reference/x.md"
HOME = "docs/README.md"
INDEX = "docs/INDEX.md"

FRONT = {"title": '"How to read the badge"', "description": '"Read a plant badge."',
         "type": "how-to", "status": "active", "created": "2026-12-01",
         "last_updated": "2026-12-01", "components": "\n  - shop"}


def front(**changes: str | None) -> str:
    """The frontmatter of a good page with these fields changed; None leaves a field out."""
    fields = {**FRONT, **changes}
    return "---\n" + "".join(
        f"{name}: {value}\n" for name, value in fields.items() if value is not None) + "---\n\n"


GOOD = (front() + "# How to read the badge\n\nOpen the shop and look at the badge beside the plant. "
        "The code is in [x.py](../../scripts/x.py).\n")
HEADINGS = (front(title='"How to <Verb Phrase>"', created="YYYY-MM-DD")
            + "# How to <Verb Phrase>\n\n<!-- say what the reader does -->\n\n"
            "## Prerequisites\n\n- <a prerequisite>\n\nTODO: write the steps\n")
#: The changes that turn the plant-shop requirement into a page requirement.
RECORD: dict[str, Any] = {
    "assigned_agent": "how-to-author", "test_required": False, "test_rationale": "a page",
    "test_spec": None, "declared_files": [{"path": PAGE, "state": "to_be_created"}]}
NO_TEST_STEPS = {"write_failing_tests", "red_gate", "prepare_wrong_versions",
                 "wrong_version_check"}


def commit_all(workspace: Path, message: str = "more") -> None:
    """Commit everything and keep the branch level with origin/main."""
    sup.git(workspace, "add", "-A")
    sup.git(workspace, "commit", "-q", "--allow-empty", "-m", message)
    sup.git(workspace, "update-ref", "refs/remotes/origin/main", "HEAD")


def make_page_project(install: Path, base: Path, *, changes: dict[str, Any] | None = None,
                      files: dict[str, str] | None = None) -> sup.Project:
    """A build-run project with a page requirement; a field changed to None is not in the record."""
    project = sup.make_project(install, base)
    record = {**_answers.RECORD, **RECORD, **(changes or {})}
    sup._put(project.workspace / _answers.RECORD_PATH, yaml.safe_dump(
        {name: value for name, value in record.items() if value is not None}, sort_keys=False))
    sup._put(project.workspace / HOME,
             "# Docs\n\n- [the badge](how-to/x.md)\n- [its values](reference/x.md)\n")
    for name, text in (files or {}).items():
        sup._put(project.workspace / name, text)
    commit_all(project.workspace, "page project")
    return project


@dataclass
class PageAuthor:
    """The stand-in author: the drafts it gives in turn; the last one is given again."""

    drafts: list[dict[str, str]]
    cases: list[BuildCase] = field(default_factory=list)
    roles: list[str] = field(default_factory=list)

    def __call__(self, profile: Any, case: BuildCase) -> tuple[Any, list[ProposedFile], Usage]:
        """Answer one call of the author with the next draft."""
        files = self.drafts.pop(0) if len(self.drafts) > 1 else self.drafts[0]
        self.cases.append(case)
        self.roles.append(profile.capability_id)
        payload = {"files": list(files), "evidence": {
            "available": False, "command": "none", "report": None, "summary": None}}
        spent = Usage(provider="native", model_id="scripted-offline", calls=0)
        return payload, [ProposedFile(name, text) for name, text in files.items()], spent


def answer_with(project: sup.Project, patch: Any, *drafts: dict[str, str]) -> PageAuthor:
    """Install the scenario of the build-run tests with these drafts of the page author."""
    sup.scenario(project, patch)
    author = PageAuthor(list(drafts) or [{PAGE: GOOD}])
    patch.setattr(build_authors, "scripted", author)
    return author


def review_says(patch: Any, *high: str) -> None:
    """Let the stand-in reviewer answer these findings of high confidence."""
    given = _answers._stand_in_payload

    def answered(role: str) -> tuple[str, dict]:
        schema, payload = given(role)
        return schema, {**payload, "high_findings": list(high)}

    patch.setattr(_answers, "_stand_in_payload", answered)


def failure(project: sup.Project) -> Any:
    """The recorded failure of the run."""
    return project.record().failure


def make_repository(root: Path, files: dict[str, str]) -> Path:
    """A git repository with one commit of these files."""
    for name, text in files.items():
        sup._put(root / name, text)
    sup.git(root, "init", "-q", "-b", "work")
    for key, value in (("user.email", "build@example.invalid"), ("user.name", "Build"),
                       ("core.autocrlf", "false"), ("core.hooksPath", "no-hooks")):
        sup.git(root, "config", key, value)
    sup.git(root, "add", "-A")
    sup.git(root, "commit", "-q", "-m", "base")
    return root


def run_check(root: Path, *options: str, page: str = PAGE) -> tuple[int, dict[str, Any]]:
    """Run the page check as its own process and return its exit code and answer."""
    done = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(CHECK), "--page", page, "--root", str(root),
         "--base", "HEAD", *options], capture_output=True, encoding="utf-8", check=False)
    assert done.stdout.strip(), done.stderr[-2000:]
    return done.returncode, json.loads(done.stdout)
