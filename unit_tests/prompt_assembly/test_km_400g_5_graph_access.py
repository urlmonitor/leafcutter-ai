"""
MODULE: unit_tests/prompt_assembly/test_km_400g_5_graph_access.py
COVERS: KM-400g-5 -- specialists are offered the graph questions exactly where the project has access;
    KM-400g-5-i -- which specialists hold the grant.

GOAL: Judge the prompts a build really writes, with the access state fixed by the test itself, so the
    result is the same on a machine with a .env above the checkout and in CI without one.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _ar400_3b_fixtures as G  # noqa: E402

REPO_ROOT = G.REPO_ROOT
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import skill_access  # noqa: E402
from agent_grant_delivery import verify_grants_delivered  # noqa: E402
from agent_skills_declaration import append_declared_skills  # noqa: E402
from template_compiler import parse_frontmatter  # noqa: E402

SKILL = "graph-query"
SKILLS_ROOT = REPO_ROOT / "templates" / "skills"
SETTINGS = {"NEO4J_URI": "bolt://marker-address:1", "NEO4J_USERNAME": "marker-user", "NEO4J_PASSWORD": "marker-word"}
GRANTED = {
    "business-analyst", "it-po", "product-owner", "research-agent", "architect-review", "brainstorm-worker",
    "documentation-expert", "architecture-diagram-author", "explanation-author", "reference-author",
    "python-coder", "frontend-coder", "sql-coder", "llm-expert", "workflow-architect",
    "test-writer", "sql-test-writer", "pr-reviewer", "status-checker",
}
GRANT = {"skill_id": SKILL, "mode": "conditional", "condition": "When asking."}
OTHER = {"skill_id": "signoff", "mode": "always"}


@pytest.fixture(autouse=True)
def _own_access_state(monkeypatch):
    """Remove the machine's own graph settings and forget what an earlier test configured."""
    for name in [n for n in os.environ if "NEO4J" in n or n == "LEAFCUTTER_ENV_FILE"]:
        monkeypatch.delenv(name)
    skill_access.reset()
    yield
    skill_access.reset()


def _package(tmp_path: Path, **settings: str) -> Path:
    """A package folder inside a project whose .env holds ``settings``; it has the real lookup code."""
    package = tmp_path / "project" / "pkg"
    (package / "knowledge").mkdir(parents=True)
    for name in ("__init__.py", "environment.py", "errors.py"):
        (package / "knowledge" / name).write_bytes((REPO_ROOT / "knowledge" / name).read_bytes())
    lines = "".join(f"{name}={value}\n" for name, value in settings.items())
    (tmp_path / "project" / ".env").write_text(lines, encoding="utf-8")
    return package


def _prompt(*grants: dict) -> str:
    return append_declared_skills("body\n", {"skills": list(grants)}, SKILLS_ROOT)


def _delivery(tmp_path: Path, text: str, *grants: dict) -> dict:
    root = tmp_path / "compiled"
    root.mkdir(exist_ok=True)
    (root / "probe.md").write_text(f"---\nname: probe\n---\n\n{text}", encoding="utf-8")
    return verify_grants_delivered(
        {"probe": list(grants)}, [root], expected_prompt_count=1, known_skill_ids={SKILL, "signoff"})


def test_with_access_the_row_and_its_condition_arrive(tmp_path):
    # covers: KM-400g-5
    # angle: criterion
    skill_access.configure(SKILLS_ROOT, _package(tmp_path, **SETTINGS))
    text = _prompt(OTHER, GRANT)
    rows = G.ability_rows(text, SKILL)
    assert len(rows) == 1 and "When asking." in rows[0]
    assert _delivery(tmp_path, text, OTHER, GRANT)["ok"]


@pytest.mark.parametrize("missing", list(SETTINGS))
def test_one_missing_setting_withholds_only_this_ability(tmp_path, missing):
    # covers: KM-400g-5
    # angle: boundary
    # must_catch: one or two of the three settings count as access
    # must_catch: every conditional ability is withheld
    present = {name: value for name, value in SETTINGS.items() if name != missing}
    skill_access.configure(SKILLS_ROOT, _package(tmp_path, **present))
    text = _prompt(OTHER, GRANT)
    assert SKILL not in text and len(G.ability_rows(text, "signoff")) == 1
    assert _delivery(tmp_path, text, OTHER, GRANT)["ok"]
    statement = skill_access.statement()
    assert missing in statement and not any(name in statement for name in present)


def test_an_agent_granted_nothing_else_gets_no_empty_section(tmp_path):
    # covers: KM-400g-5
    # angle: boundary
    skill_access.configure(SKILLS_ROOT, _package(tmp_path))
    text = _prompt(GRANT)
    assert text.strip() == "body"
    assert _delivery(tmp_path, text, GRANT)["ok"]


def test_the_delivery_check_still_catches_a_lost_or_leftover_row(tmp_path):
    # covers: KM-400g-5
    # angle: discrimination
    # must_catch: the delivery check ignores this ability altogether
    package = _package(tmp_path, **SETTINGS)
    skill_access.configure(SKILLS_ROOT, package)
    offered = _prompt(OTHER, GRANT)
    assert not _delivery(tmp_path, _prompt(OTHER), OTHER, GRANT)["ok"], "a lost row went unnoticed"
    (package.parent / ".env").write_text("", encoding="utf-8")
    skill_access.configure(SKILLS_ROOT, package)
    assert not _delivery(tmp_path, offered, OTHER, GRANT)["ok"], "a leftover row went unnoticed"


def test_the_statement_says_what_happened_and_never_a_value(tmp_path, capsys, monkeypatch):
    # covers: KM-400g-5
    # angle: failure
    package = _package(tmp_path, **SETTINGS)
    skill_access.configure(SKILLS_ROOT, package)
    statements = [skill_access.statement()]
    assert SKILL in statements[0] and "rebuild" in statements[0].lower()
    monkeypatch.setenv("LEAFCUTTER_ENV_FILE", str(tmp_path / "absent.env"))
    skill_access.configure(SKILLS_ROOT, package)
    statements.append(skill_access.statement())
    assert "read" in statements[1] and SKILL not in _prompt(OTHER, GRANT)
    monkeypatch.delenv("LEAFCUTTER_ENV_FILE")
    (package.parent / ".env").write_bytes(b"NEO4J_PASSWORD=marker-word\xff\n")
    skill_access.configure(SKILLS_ROOT, package)
    statements.append(skill_access.statement())
    assert "could not be read" in statements[2]
    shown = "".join(statements) + "".join(capsys.readouterr())
    assert not any(value in shown for value in SETTINGS.values())


def test_a_package_without_the_lookup_code_counts_as_no_access(tmp_path):
    # covers: KM-400g-5
    # angle: failure
    bare = tmp_path / "pkg"
    bare.mkdir()
    skill_access.configure(SKILLS_ROOT, bare)
    assert SKILL not in _prompt(OTHER, GRANT) and SKILL in skill_access.statement()


@pytest.mark.parametrize("value", ["", " Neo4j", " other"])
def test_an_unknown_or_empty_need_stops_the_build(tmp_path, value):
    # covers: KM-400g-5
    # angle: failure
    # must_catch: a mistyped need counts as no need, so the skill is always offered
    skill = tmp_path / "skills" / "probe"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(f"---\nname: probe\nrequires_access:{value}\n---\n", encoding="utf-8")
    with pytest.raises(ValueError, match="requires_access"):
        skill_access.configure(tmp_path / "skills", _package(tmp_path, **SETTINGS))


@pytest.mark.parametrize("place", ["process", "named file", "package names", "hosted default user"])
def test_access_is_found_wherever_the_command_finds_it(tmp_path, monkeypatch, place):
    # covers: KM-400g-5
    # angle: boundary
    # must_catch: the build has a narrower lookup of its own
    settings: dict[str, str] = {}
    if place == "process":
        for name, value in SETTINGS.items():
            monkeypatch.setenv(name, value)
    elif place == "named file":
        named = tmp_path / "elsewhere.env"
        named.write_text("".join(f"{k}={v}\n" for k, v in SETTINGS.items()), encoding="utf-8")
        monkeypatch.setenv("LEAFCUTTER_ENV_FILE", str(named))
    elif place == "package names":
        settings = {f"LEAFCUTTER_{name}": value for name, value in SETTINGS.items()}
    else:
        settings = {"NEO4J_URI": "neo4j+s://marker.databases.neo4j.io", "NEO4J_PASSWORD": "marker-word"}
    skill_access.configure(SKILLS_ROOT, _package(tmp_path, **settings))
    assert len(G.ability_rows(_prompt(OTHER, GRANT), SKILL)) == 1, skill_access.statement()


def test_the_access_decision_opens_no_connection(tmp_path):
    # covers: KM-400g-5
    # angle: failure
    # must_catch: the build probes the graph, or needs the database driver
    package = _package(tmp_path, **SETTINGS)
    code = (
        "import socket, sys\n"
        "calls = []\n"
        "def refuse(*a, **k):\n    calls.append(a)\n    raise OSError('no network in this test')\n"
        "socket.socket.connect = socket.create_connection = socket.getaddrinfo = refuse\n"
        "for name in ('neo4j', 'certifi', 'pydantic'):\n    sys.modules[name] = None\n"
        "from pathlib import Path\nimport skill_access\n"
        "skill_access.configure(Path(sys.argv[1]), Path(sys.argv[2]))\n"
        "print(len(calls), skill_access.statement())\n"
    )
    done = subprocess.run([sys.executable, "-c", code, str(SKILLS_ROOT), str(package)], cwd=REPO_ROOT / "scripts",
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("0 graph questions: offered"), done.stdout


def test_without_access_the_other_rows_are_unchanged_and_in_order(tmp_path):
    # covers: KM-400g-5
    # angle: discrimination
    third = {"skill_id": "knowledge-query", "mode": "conditional", "condition": "For keywords."}
    skill_access.configure(SKILLS_ROOT, _package(tmp_path))
    assert _prompt(OTHER, GRANT, third) == _prompt(OTHER, third)


def test_the_statement_asks_for_a_rebuild_in_both_states(tmp_path):
    # covers: KM-400g-5
    # angle: criterion
    package = _package(tmp_path, **SETTINGS)
    skill_access.configure(SKILLS_ROOT, package)
    assert "Rebuild after removing" in skill_access.statement()
    (package.parent / ".env").write_text("", encoding="utf-8")
    skill_access.configure(SKILLS_ROOT, package)
    assert "Rebuild after adding" in skill_access.statement()


def test_exactly_the_listed_specialists_hold_the_grant():
    # covers: KM-400g-5-i
    # angle: real_artifact
    holders = {}
    for path in sorted((REPO_ROOT / "templates" / "agents").glob("*.md")):
        front, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
        for entry in front.get("skills") or []:
            if isinstance(entry, dict) and entry.get("skill_id") == SKILL:
                holders[front["name"]] = (entry, front["tools"])
    assert set(holders) == GRANTED
    for name, (entry, tools) in holders.items():
        assert {"Skill", "Bash"} <= set(re.split(r",\s*", tools)), name
        condition = " ".join(entry["condition"].split())
        assert entry["mode"] == "conditional", name
        assert all(word in condition for word in ("tests", "dependents", "below", "component", "before")), name


def _package_copy(project: Path) -> Path:
    """Copy the package's tracked files into ``project`` (plain files: Windows may forbid symlinks)."""
    listed = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "-z"], capture_output=True, check=True)
    package = project / "pkg"
    for name in listed.stdout.decode("utf-8").split("\0"):
        source = REPO_ROOT / name
        if not name or name.split("/")[0] in {"tests", "unit_tests", "tickets", "leafcutter-web"} or not source.is_file():
            continue
        (package / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, package / name)
    return package


def _conditions() -> set[str]:
    """The raw condition texts of all grants of this ability."""
    fronts = (parse_frontmatter(p.read_text(encoding="utf-8"))[0] for p in (REPO_ROOT / "templates/agents").glob("*.md"))
    return {e["condition"] for f in fronts for e in f.get("skills") or [] if isinstance(e, dict) and e["skill_id"] == SKILL}


def test_the_19_grants_carry_one_identical_single_line_condition():
    # covers: KM-400g-5-i
    # angle: boundary
    assert len(_conditions()) == 1
    condition = _conditions().pop()
    assert "\n" not in condition and "|" not in condition


def test_every_grant_allows_the_direct_question_and_leaves_open_searches_alone():
    # covers: KM-400g-5-i
    # angle: criterion
    for condition in _conditions():
        assert "ask the graph yourself" in condition
        assert "Open searches still go where your instructions send them" in condition


def _build(package: Path, env: dict[str, str]) -> str:
    done = subprocess.run(
        [sys.executable, str(package / "scripts" / "build.py"), "--target-dir", str(package.parent)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=G.BUILD_TIMEOUT)
    assert done.returncode == 0, (done.stdout + done.stderr)[-2000:]
    return done.stdout + done.stderr


def _assert_offered_to(project: Path, expected: set[str]) -> None:
    """On every platform, exactly ``expected`` have the row and nobody else mentions the skill."""
    roots = G.compiled_agent_roots(project)
    assert len(roots) >= 2
    for root in roots:
        prompts = {p.stem: p.read_text(encoding="utf-8") for p in root.glob("*.md")}
        assert GRANTED <= set(prompts)
        offered = {name for name, text in prompts.items() if G.ability_rows(text, SKILL)}
        mentioned = {name for name, text in prompts.items() if SKILL in text}
        assert offered == mentioned == expected, root


def _assert_no_value_written(project: Path, settings: Path) -> None:
    """No built file holds a setting's value; the settings file itself is left out."""
    written = [p for p in (project / ".leafcutter").rglob("*") if p.is_file()]
    written += [p for p in project.glob("*") if p.is_file() and p != settings]
    assert len(written) > 100
    assert not [str(p) for p in written if any(v.encode() in p.read_bytes() for v in SETTINGS.values())]


@pytest.mark.shared_layout_mutator
def test_real_builds_follow_the_env_file_in_both_directions(tmp_path):
    # covers: KM-400g-5
    # covers: KM-400g-5-i
    # angle: deployed
    # must_catch: the state is only right on the first build
    project = tmp_path / "project"
    package = _package_copy(project)
    env = {k: v for k, v in os.environ.items() if "NEO4J" not in k and k != "LEAFCUTTER_ENV_FILE"}
    env["PYTHONIOENCODING"] = "utf-8"
    settings = project / ".env"
    registry = (package / "config" / "agent_registry.json").read_bytes()
    settings.write_text("", encoding="utf-8")  # also shields the test from a .env further up
    for access in (False, True, False):
        settings.write_text("".join(f"{k}={v}\n" for k, v in SETTINGS.items()) if access else "", encoding="utf-8")
        out = _build(package, env)
        lines = [line for line in out.splitlines() if line.startswith("graph questions")]
        assert len(lines) == 1 and ("NEO4J_URI" in lines[0]) is not access, lines
        assert not any(value in out for value in SETTINGS.values())
        _assert_offered_to(project, GRANTED if access else set())
        _assert_no_value_written(project, settings)
        assert (package / "config" / "agent_registry.json").read_bytes() == registry
        assert (project / ".leafcutter" / "skills" / SKILL / "SKILL.md").is_file()
