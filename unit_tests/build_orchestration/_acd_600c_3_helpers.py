"""
MODULE: unit_tests/build_orchestration/_acd_600c_3_helpers.py
GOAL: Scratch git repository, lane-command runners and harness driver for the
    ACD-600c-3 and ACD-600c-3-i tests.

Not a test file (no test_ prefix), so pytest never collects it. Records are
written with yaml.safe_dump. The fixture covers tags are assembled from parts so
this repository's own tag scan never reads a fixture id here. claim, mark_done
and release are real subprocesses of fast_lane.py; the lane is the real
fast-lane-ship.js template under the engine harness.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
FAST_LANE = REPO_ROOT / "scripts" / "build_orchestration" / "fast_lane.py"
WORKFLOW = REPO_ROOT / "templates" / "workflows-js" / "fast-lane-ship.js"
_UNIT_TESTS = REPO_ROOT / "unit_tests"
if str(FAST_LANE.parent) not in sys.path:
    sys.path.insert(0, str(FAST_LANE.parent))
if str(_UNIT_TESTS) not in sys.path:
    sys.path.insert(0, str(_UNIT_TESTS))

from _workflow_engine_harness import run_workflow_under_e2  # noqa: E402

import workflows._fast_lane_claim_fixtures as claim_fx  # noqa: E402
import workflows.test_inf_700a_1 as lane_base  # noqa: E402

GOAL = "BO-2400"
PARENT = "BO-2400d"
SIBLING = "BO-2400f"
LEAVES = [f"{PARENT}-{n}" for n in range(1, 9)]
LAST = f"{PARENT}-8"
EARLIER = f"{PARENT}-3"
UNRELATED = "BO-2999-1"


def _env(ceiling: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "HOOK_"))}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["GIT_CEILING_DIRECTORIES"] = str(ceiling)
    # The fixture tests need no third-party plugin; loading them triples each inner pytest start.
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    return env


class Repo:
    """A scratch project holding the BO-2400 family, by default a git repository."""

    def __init__(self, base: Path, *, open_leaf: str | None = None, git: bool = True) -> None:
        self.base = base
        self.root = base / "repo"
        self.ac_root = self.root / "docs" / "acceptance-criteria"
        (self.ac_root / "test-component").mkdir(parents=True)
        (self.root / "unit_tests").mkdir()
        (self.root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        (self.root / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
        self.record(GOAL, level="L0", work_status="todo", covered_by=[PARENT, SIBLING])
        self.record(PARENT, level="L1", work_status="todo", covered_by=LEAVES)
        self.record(SIBLING, level="L1", work_status="todo")
        for leaf in LEAVES:
            status = "todo" if leaf in (LAST, open_leaf) else "done"
            self.record(leaf, level="L2", work_status=status)
        self.cover("test_family.py", LEAVES)
        if git:
            self.git("init", "-q")
            for key, value in (("user.name", "t"), ("user.email", "t@example.invalid"),
                               ("core.autocrlf", "false"), ("commit.gpgsign", "false"),
                               ("core.hooksPath", str(base / "no-hooks"))):
                self.git("config", key, value)
            self.commit_all("seed")

    def path(self, ac_id: str) -> Path:
        return self.ac_root / "test-component" / f"{ac_id}.yaml"

    def rel(self, ac_id: str) -> str:
        return self.path(ac_id).relative_to(self.root).as_posix()

    def record(self, ac_id: str, *, level: str, work_status: str,
               covered_by: list[str] | None = None) -> None:
        data = {
            "id": ac_id, "title": f"ACD-600c-3 fixture {ac_id}",
            "component": "build-orchestration", "level": level, "status": "active",
            "work_status": work_status, "readiness": "approved", "priority": "medium",
            "depends_on": [], "covered_by": covered_by or [], "implemented_by": [],
            "amended_by": [], "superseded_by": None,
        }
        self.path(ac_id).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    def cover(self, name: str, ac_ids: list[str]) -> None:
        tag = "# " + "covers: "
        body = "".join(
            f"def test_{i.lower().replace('-', '_')}():\n    {tag}{i}\n    assert True\n\n\n"
            for i in ac_ids
        )
        (self.root / "unit_tests" / name).write_text(body, encoding="utf-8")

    def work_status(self, ac_id: str) -> str:
        return yaml.safe_load(self.path(ac_id).read_text(encoding="utf-8"))["work_status"]

    def bytes_of(self, ac_id: str) -> bytes:
        return self.path(ac_id).read_bytes()

    def run(self, argv: list) -> subprocess.CompletedProcess:
        return subprocess.run(
            [str(a) for a in argv], cwd=str(self.root), env=_env(self.base),
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            check=False, timeout=240,
        )

    def git(self, *args: str) -> str:
        proc = self.run(["git", *args])
        assert proc.returncode == 0, f"git {args} failed: {proc.stderr}"
        return proc.stdout.strip()

    def commit_all(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def head(self) -> str:
        return self.git("rev-parse", "HEAD")

    def git_dir_files(self) -> set[str]:
        """Files in the git directory other than git's own objects, logs and index."""
        git_dir = Path(self.git("rev-parse", "--absolute-git-dir"))
        found = {p.relative_to(git_dir).as_posix() for p in git_dir.rglob("*") if p.is_file()}
        return {f for f in found if not f.startswith(("objects/", "logs/")) and f != "index"}

    def lane(self, *args: str) -> tuple[subprocess.CompletedProcess, dict]:
        """Run one real fast_lane.py subcommand; return the process and its JSON."""
        proc = self.run([sys.executable, FAST_LANE, *args])
        lines = proc.stdout.strip().splitlines()
        assert lines, f"no JSON from fast_lane {args[0]}: exit {proc.returncode} {proc.stderr}"
        return proc, json.loads(lines[-1])

    def patched_lane(self, patch: str, *args: str) -> subprocess.CompletedProcess:
        """Run a real fast_lane.py subcommand in a child process after the lines of *patch*."""
        script = (
            "import os, sys\n"
            f"sys.path.insert(0, {str(FAST_LANE.parent)!r})\n"
            "import fast_lane\nimport _fl_parent_rollup as rollup\n"
            f"{patch}\nsys.exit(fast_lane.main(sys.argv[1:]))\n"
        )
        return self.run([sys.executable, "-c", script, *args])

    def claim(self, *ac_ids: str) -> None:
        proc, answer = self.lane("claim", "--ac-ids", ",".join(ac_ids), "--ac-root", str(self.ac_root))
        assert proc.returncode == 0 and answer["claimed"] == list(ac_ids), answer

    def mark_done(self, *ac_ids: str) -> tuple[subprocess.CompletedProcess, dict]:
        return self.lane(*self.mark_done_args(*ac_ids))

    def mark_done_args(self, *ac_ids: str) -> list[str]:
        return ["mark_done", "--ac-ids", ",".join(ac_ids or (LAST,)),
                "--ac-root", str(self.ac_root), "--test-root", str(self.root)]

    def release(self) -> tuple[subprocess.CompletedProcess, dict]:
        return self.lane(*self.release_args())

    def release_args(self) -> list[str]:
        return ["release", "--ac-ids", LAST, "--ac-root", str(self.ac_root)]

    def save_file(self) -> Path:
        """Where the roll-up keeps the parents' bytes."""
        import _fl_parent_rollup

        return Path(self.git("rev-parse", "--absolute-git-dir")) / _fl_parent_rollup._SAVE_NAME


def closed_ids(answer: dict) -> list[str]:
    """Ids in parents.closed of a mark_done answer."""
    assert "parents" in answer, f"mark_done reports no parents: {answer}"
    return [entry["id"] for entry in answer["parents"]["closed"]]


def run_lane(
    repo: Repo,
    commit_reply: dict[str, Any] | None = None,
    release_reply: dict[str, Any] | None = None,
) -> Any:
    """Run the real workflow with *repo* as its workspace, claiming the last leaf."""
    workspace = Path(repo.root.as_posix())
    responses = lane_base._full_success_responses(workspace, [LAST])
    responses["claim-connected"] = claim_fx.claim_ran([LAST], message="claimed 1 AC")
    if commit_reply is not None:
        responses["fastlane-commit"] = commit_reply
    if release_reply is not None:
        responses["release-on-commit-fail"] = release_reply
    result = run_workflow_under_e2(WORKFLOW, timeout=60, label_responses=responses, args={"ac": LAST})
    assert result.error == "", f"harness error: {result.error}"
    return result


def prompt_of(result: Any, label: str) -> str:
    found = [c for c in result.agent_calls if c.label == label]
    assert len(found) == 1, f"expected one {label} dispatch, got {len(found)}"
    return str(found[0].prompt)


def command_in(prompt: str, subcommand: str) -> list[str]:
    """The arguments after fast_lane.py of the *subcommand* line in a dispatch prompt."""
    for line in prompt.splitlines():
        if not line.strip().startswith("python "):
            continue
        words = shlex.split(line)
        if words[1].endswith("/fast_lane.py") and words[2] == subcommand:
            return words[2:]
    raise AssertionError(f"no fast_lane.py {subcommand} command in the prompt: {prompt}")
