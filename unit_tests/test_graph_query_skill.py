"""
MODULE: unit_tests/test_graph_query_skill.py
COVERS: KM-400g-4 -- the graph questions ship as a skill plus a launcher that works as documented.

GOAL: Execute the command the skill tells the reader to run, from a project folder shaped like an
    adopter's, so a path that exists only in this source tree cannot pass (KI-KM-20261009).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SKILL = _REPO_ROOT / "templates" / "skills" / "graph-query" / "SKILL.md"
_LAUNCHER = _REPO_ROOT / "templates" / "scripts" / "graph_ask.py"
_COMMAND = re.compile(r"^python (\S*graph_ask\.py) (\w+)", re.MULTILINE)


def _documented() -> list[tuple[str, str]]:
    """Return (script path, question) of every command line in the skill, placeholder resolved."""
    text = _SKILL.read_text(encoding="utf-8").replace("{{config.output_root}}", ".leafcutter")
    return _COMMAND.findall(text)


def _project(tmp_path: Path, package: bool = True) -> Path:
    """Build an adopter-shaped project folder: installed launcher plus a renamed package folder."""
    project = tmp_path / "my-project"
    scripts = project / ".leafcutter" / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy(_LAUNCHER, scripts / "graph_ask.py")
    (project / ".env").write_text("", encoding="utf-8")
    if package:
        shutil.copytree(_REPO_ROOT / "knowledge", project / "vendored-package" / "knowledge",
                        ignore=shutil.ignore_patterns("__pycache__"))
    return project


def _run(project: Path, *command: str, prelude: str = "") -> subprocess.CompletedProcess:
    """Run a documented command from the project's top folder without any graph settings."""
    env = {k: v for k, v in os.environ.items()
           if "NEO4J" not in k and k not in {"PYTHONPATH", "LEAFCUTTER_ENV_FILE", "SSL_CERT_FILE"}}
    argv = [sys.executable, *command]
    if prelude:
        code = f"import runpy, sys; {prelude}; sys.argv = {list(command)!r}; runpy.run_path(sys.argv[0], run_name='__main__')"
        argv = [sys.executable, "-c", code]
    return subprocess.run(argv, cwd=project, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)


def test_the_skills_own_command_runs_from_a_project_folder(tmp_path):
    # covers: KM-400g-4
    # angle: reachability
    documented = _documented()
    assert {question for _, question in documented} == {"tests", "adrs", "dependents", "tree"}
    assert len({script for script, _ in documented}) == 1
    project = _project(tmp_path)
    done = _run(project, documented[0][0], documented[0][1], "KM-400g-1")
    # Reaching the settings check proves launcher, package lookup and the ask command are connected.
    assert done.returncode == 2, done.stdout + done.stderr
    assert "LEAFCUTTER_NEO4J_URI" in done.stderr and "Traceback" not in done.stderr


def test_launcher_also_works_from_the_package_itself(tmp_path):
    # covers: KM-400g-4
    # angle: boundary
    done = _run(tmp_path, str(_LAUNCHER), "--help")
    assert done.returncode == 0, done.stderr
    assert all(question in done.stdout for question in ("tests", "adrs", "dependents", "tree"))


def test_missing_package_and_missing_dependency_are_named(tmp_path):
    # covers: KM-400g-4
    # angle: failure
    bare = _project(tmp_path / "bare", package=False)
    done = _run(bare, ".leafcutter/scripts/graph_ask.py", "tests", "X-1")
    assert done.returncode == 2 and "package" in done.stderr and "Traceback" not in done.stderr

    full = _project(tmp_path / "full")
    for missing in ("pydantic", "neo4j"):
        settings = "import os; os.environ.update(LEAFCUTTER_NEO4J_URI='bolt://localhost:1', " \
                   "LEAFCUTTER_NEO4J_USERNAME='u', LEAFCUTTER_NEO4J_PASSWORD='p')"
        done = _run(full, ".leafcutter/scripts/graph_ask.py", "tests", "X-1",
                    prelude=f"sys.modules[{missing!r}] = None; {settings}")
        assert done.returncode == 2, done.stdout + done.stderr
        assert missing in done.stderr and "requirements-neo4j.txt" in done.stderr
        assert "Traceback" not in done.stderr


def test_skill_is_registered_and_says_when_to_use_it():
    # covers: KM-400g-4
    # angle: criterion
    frontmatter = yaml.safe_load(_SKILL.read_text(encoding="utf-8").split("---")[1])
    assert frontmatter["name"] == "graph-query" and "Use when" in frontmatter["description"]
    assert not frontmatter.get("disable-model-invocation"), "agents could not reach the skill"
    registry = json.loads((_REPO_ROOT / "config" / "skill_registry.json").read_text(encoding="utf-8"))
    entry = next(item for item in registry["skills"] if item["id"] == "graph-query")
    assert entry["portable"] is True and not entry.get("internal")


@pytest.mark.shared_layout_reader
def test_a_fresh_install_carries_skill_and_launcher(shared_reference_layout):
    # covers: KM-400g-4
    # angle: deployed
    layout = Path(shared_reference_layout)
    skill = (layout / ".claude" / "skills" / "graph-query" / "SKILL.md").read_text(encoding="utf-8")
    assert "{{" not in skill
    scripts = {script for script, _ in _COMMAND.findall(skill)}
    assert len(scripts) == 1 and (layout / scripts.pop()).is_file()
