"""
MODULE: tests.kernel.integration.build_run.producers._web_support
GOAL: A small web project inside the build-run workspace, and the stand-in answers of the test
    writer and frontend-coder for it.
BUSINESS CONTEXT: BO-3500e-2. The gates, the claim, the admission and the wrong-version runs are
    the real ones. The packages are JavaScript stand-ins that judge the specs and sources they
    are given, or the packages installed for leafcutter-web.
ARCHITECTURE: Not a test module. Built on tests.kernel.integration.build_run._support, whose
    requirement constants are replaced for the length of one test.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

from kernel.contracts.capability import Usage
from kernel.standalone_agent.families import build_authors
from kernel.standalone_agent.families.build_case import ProposedFile
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

AC_ID = _answers.AC_ID
SOURCE = "web/src/badge.ts"
SPEC = "web/__tests__/badge.test.ts"
REPOSITORY = Path(__file__).resolve().parents[5]
REAL_PACKAGES = REPOSITORY / "leafcutter-web" / "node_modules"

BEFORE = 'export function availability(stock: number): string {\n  return "in-stock";\n}\n'
_CHOICE = 'stock > 0 ? "in-stock" : "out-of-stock"'
AFTER = f"// {AC_ID}\n" + BEFORE.replace('"in-stock"', _CHOICE)
#: Passes every test, but declares a number and returns a text.
WRONGLY_TYPED = AFTER.replace("): string", "): number")

_VITEST = r"""
import { readFileSync } from "node:fs";
const args = process.argv.slice(2);
const at = args.indexOf("--testNamePattern");
const wanted = at < 0 ? /./ : new RegExp(args[at + 1]);
const source = readFileSync("src/badge.ts", "utf-8").replace("export ", "").replaceAll(/: (number|string)/g, "");
const availability = new Function(`${source}; return availability;`)();
const CASE = /it\("([^"]+)"[^]*?availability\((\d+)\)\)\.toBe\("([^"]+)"\)/g;
const testResults = args.filter((name) => name.endsWith(".test.ts")).map((name) => {
  const assertionResults = [...readFileSync(name, "utf-8").matchAll(CASE)]
    .filter(([, title]) => wanted.test(title))
    .map(([, title, stock, word]) => {
      const said = availability(Number(stock));
      return said === word ? { title, status: "passed", failureMessages: [] }
        : { title, status: "failed", failureMessages: [`AssertionError: expected ${said} to be ${word}`] };
    });
  const failed = assertionResults.some((one) => one.status === "failed");
  return { name, status: failed ? "failed" : "passed", message: "", assertionResults };
});
console.log(JSON.stringify({ testResults }));
"""

_TSC = r"""
const { readFileSync } = require("node:fs");
if (process.argv[2] === "--showConfig") {
  console.log(JSON.stringify({ files: ["./src/badge.ts", "./__tests__/badge.test.ts"] }));
} else if (readFileSync("src/badge.ts", "utf-8").includes("): number")) {
  console.log("src/badge.ts(3,3): error TS2322: Type 'string' is not assignable to type 'number'.");
  process.exitCode = 2;
}
"""

_TSCONFIG = """{
  "compilerOptions": {
    "target": "ES2022", "lib": ["ES2022", "DOM"], "module": "esnext",
    "moduleResolution": "bundler", "strict": true, "skipLibCheck": true, "types": [],
    "noEmit": true
  },
  "include": ["src", "__tests__"]
}
"""


def spec(*, stock: int = 0) -> str:
    """The proposed vitest file; its first test is red on the unchanged code for stock 0."""
    word = "in-stock" if stock else "out-of-stock"
    cases = ((_answers.TEST_NAMES[0], stock, word), (_answers.TEST_NAMES[1], 3, "in-stock"))
    head = ('import { expect, it } from "vitest";\n\n'
            'import { availability } from "../src/badge";\n')
    return head + "".join(
        f'\nit("{name}", () => {{\n  // covers: {AC_ID}\n  // angle: criterion\n'
        f'  expect(availability({number})).toBe("{expected}");\n}});\n'
        for name, number, expected in cases)


def _link(target: Path, link: Path) -> None:
    """Link a folder; Windows takes a junction, which needs no special right."""
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True,
                       capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


def put_packages(web: Path, *, real: bool) -> None:
    """Give the web project its packages: the real ones, or stand-ins at the same places."""
    if real:
        assert (REAL_PACKAGES / "vitest" / "vitest.mjs").is_file(), (
            f"vitest is not installed in {REAL_PACKAGES}; run npm ci in leafcutter-web")
        _link(REAL_PACKAGES, web / "node_modules")
        return
    assert shutil.which("node"), "node is not on PATH; this proof needs it"
    sup._put(web / "node_modules" / "vitest" / "vitest.mjs", _VITEST)
    sup._put(web / "node_modules" / ".bin" / "vitest", "#!/bin/sh\nexit 9\n")
    sup._put(web / "node_modules" / "typescript" / "bin" / "tsc", _TSC)


def make_web_project(install: Path, base: Path, patch: Any, *, real: bool = False,
                     changes: dict[str, Any] | None = None) -> sup.Project:
    """A build-run project whose requirement is a front-end one, level with origin/main."""
    wrong = {_answers.SOLD_OUT: (_CHOICE, '"in-stock"'),
             _answers.STOCKED: (_CHOICE, '"out-of-stock"')}
    for name, value in (("SOURCE_PATH", SOURCE), ("TEST_PATH", SPEC), ("BEFORE", BEFORE),
                        ("WRONG", wrong)):
        patch.setattr(_answers, name, value)
    entries: Any = _answers.RECORD["test_spec"]
    design = [{**entry, "target_dir": "web/__tests__/", "framework": "vitest"}
              for entry in entries]
    project = sup.make_project(install, base, changes={
        "assigned_agent": "frontend-coder", "test_spec": design,
        "declared_files": [{"path": SOURCE, "state": "existing"}], **(changes or {})})
    web = project.workspace / "web"
    sup._put(web / "package.json", '{"name": "web", "private": true, "type": "module"}\n')
    sup._put(web / "tsconfig.json", _TSCONFIG)
    sup._put(web / "vitest.config.ts",
             'export default { test: { include: ["**/*.test.{ts,tsx}"] } };\n')
    sup._put(project.workspace / ".gitignore", "__pycache__/\n.pytest_cache/\nnode_modules\n")
    sup.git(project.workspace, "add", "-A")
    sup.git(project.workspace, "commit", "-q", "-m", "web project")
    sup.git(project.workspace, "update-ref", "refs/remotes/origin/main", "HEAD")
    put_packages(web, real=real)
    return project


@dataclass
class Authors:
    """The stand-in authors: the drafts each gives in turn; the last one is given again."""

    specs: list[dict[str, str]]
    codes: list[dict[str, str]]
    seen: list[tuple[str, list[str]]] = field(default_factory=list)
    """Per call: the role's kind of write and the workspace files at that moment."""
    workspace: Path | None = None

    def __call__(self, profile: Any, case: Any) -> tuple[Any, list[ProposedFile], Usage]:
        tests = profile.writes == "new-tests"
        drafts = self.specs if tests else self.codes
        files = drafts.pop(0) if len(drafts) > 1 else drafts[0]
        self.seen.append((profile.writes, snapshot(self.workspace) if self.workspace else []))
        unobserved = {"available": False, "command": "vitest", "report": None, "summary": None}
        payload: dict[str, Any] = {profile.files_key: list(files),
                                   profile.evidence_key: unobserved}
        if not tests:
            payload["consumed_tests"] = list(case.supplied_tests)
        spent = Usage(provider="native", model_id="scripted-offline", calls=0)
        return payload, [ProposedFile(name, text) for name, text in files.items()], spent


def snapshot(workspace: Path) -> list[str]:
    """Every file of the workspace with its content, without git's, the packages' and the run's own folders."""
    return sorted(
        f"{path.relative_to(workspace).as_posix()}\n{path.read_bytes()!r}"
        for path in workspace.rglob("*")
        if path.is_file() and not {".git", ".build-runs", "node_modules"} & set(path.parts))


def answer_with(project: sup.Project, patch: Any, *, specs: list[dict[str, str]] | None = None,
                codes: list[dict[str, str]] | None = None) -> Authors:
    """Install the scenario of the build-run tests with web drafts from both authors."""
    sup.scenario(project, patch)
    authors = Authors(specs or [{SPEC: spec()}], codes or [{SOURCE: AFTER}],
                      workspace=project.workspace)
    patch.setattr(build_authors, "scripted", authors)
    return authors
