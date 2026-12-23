"""
MODULE: unit_tests/reference/test_bo4500a_5_ix_commit_step_components.py
GOAL: BO-4500a-5-ix - the shared commit step's component diagram shows all six routes reaching
    commit_changes.py through the commit agent, no route connected to git around the step, the
    step using the checks, the serialisation guard and remedy_handoff.py, and the COMMIT-ANSWER
    block drawn with no consumer (none carries it on main; ADR-086 §7.1 freezes new adoptions).
BUSINESS CONTEXT: The diagram is how a reader learns where committing happens after the
    migration. A route drawn with its own path to version control, or a route missing, teaches
    the opposite of what was built.
ARCHITECTURE: Pure checker over the C4 mermaid text, the frontmatter's related_code and the
    pages that must link the diagram; damaged copies prove it discriminates.
"""

from __future__ import annotations

import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COMPONENT_PAGE = _REPO_ROOT / "docs" / "architecture" / "components" / "build-orchestration.md"
DIAGRAM_DIR = _REPO_ROOT / "docs" / "architecture" / "diagrams"
SHARED_BLOCK_DIAGRAM = DIAGRAM_DIR / "c3-037-shared-block-install-and-identity-check-components.md"
_LINK_RE = re.compile(r"\]\(\.\./diagrams/(c3-\d+-shared-commit-step-callers-[^)]*\.md)\)")
_FM_RE = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
_MERMAID_RE = re.compile(r"```mermaid\n(.*?)```", re.DOTALL)
_NODE_RE = re.compile(r'^\s*(Component|ComponentDb|System_Ext)\((\w+),\s*"([^"]*)",\s*"([^"]*)"(?:,\s*"([^"]*)")?\)', re.M)
_REL_RE = re.compile(r'^\s*Rel\((\w+),\s*(\w+),\s*"([^"]*)"', re.M)

ROUTES = ("plan-feature.js", "quick-fix.js", "fast-lane-ship.js", "finalize-feature.js", "commit.js", "build-feature.js")
# No route template on main carries the COMMIT-ANSWER marker pair, and ADR-086 §7.1 freezes new
# adoptions (§7.3: fast-lane-ship and quick-fix move to their tier-3 graph commit node instead).
COMMIT_ANSWER_CONSUMERS: tuple[str, ...] = ()
# The depth-0 parties that engage a specialist on main: commit.js and build-feature's phase loop.
ENGAGERS = ("commit.js", "build-feature.js")


def diagram_path() -> Path:
    """Return the component diagram the build-orchestration page links."""
    match = _LINK_RE.search(COMPONENT_PAGE.read_text(encoding="utf-8"))
    assert match, "build-orchestration.md links no shared-commit-step component diagram"
    return DIAGRAM_DIR / match.group(1)


def parse(text: str) -> tuple[dict[str, tuple[str, str]], list[tuple[str, str]]]:
    """Return ({id: (label, technology + description)}, [(from, to)]) from the mermaid blocks."""
    nodes: dict[str, tuple[str, str]] = {}
    rels: list[tuple[str, str]] = []
    for block in _MERMAID_RE.findall(text):
        for _kind, node_id, label, second, third in _NODE_RE.findall(block):
            nodes[node_id] = (label, f"{second} {third}")
        rels += [(a, b) for a, b, _ in _REL_RE.findall(block)]
    return nodes, rels


def _find(nodes: dict[str, tuple[str, str]], needle: str) -> str | None:
    """Return the id of the one node whose label contains needle, else None."""
    hits = [i for i, (label, _) in nodes.items() if needle in label]
    return hits[0] if len(hits) == 1 else None


def _route_problems(routes: dict[str, str | None], rels: list[tuple[str, str]], agent: str, step: str, block: str) -> list[str]:
    """Return the per-route connection problems (agent edge, step bypass, COMMIT-ANSWER use)."""
    problems: list[str] = []
    for route, rid in routes.items():
        if rid is None:
            continue
        if (rid, agent) not in rels:
            problems.append(f"route: {route} has no connection to the commit agent")
        if (rid, step) in rels:
            problems.append(f"route: {route} connects to the step without the commit agent")
        shares = (rid, block) in rels
        if shares and route not in COMMIT_ANSWER_CONSUMERS:
            problems.append(f"route: {route} drawn as a COMMIT-ANSWER consumer, which it is not on main (ADR-086 §7.1)")
        if route in COMMIT_ANSWER_CONSUMERS and not shares:
            problems.append(f"route: {route} does not share the COMMIT-ANSWER block")
    return problems


def _step_problems(nodes: dict[str, tuple[str, str]], rels: list[tuple[str, str]], named: dict[str, str]) -> list[str]:
    """Return the block, git, agent-to-step and step-dependency problems."""
    agent, step, git, block = named["commit agent"], named["commit_changes.py"], named["git"], named["COMMIT-ANSWER"]
    problems: list[str] = []
    if "ADR-086" not in " ".join(nodes[block]):
        problems.append("block: COMMIT-ANSWER is not marked as frozen by ADR-086")
    problems += [f"git: {a} -> git bypasses the step" for a, b in rels if b == git and a != step]
    if (step, git) not in rels:
        problems.append("git: the step does not write to git")
    if (agent, step) not in rels:
        problems.append("agent: the commit agent does not call the step")
    for key in ("Project checks", "serialisation guard", "remedy_handoff.py"):
        if (step, named[key]) not in rels:
            problems.append(f"step: does not use {key}")
    return problems


def _specialist_problems(rels: list[tuple[str, str]], routes: dict[str, str | None], agent: str, specialist: str) -> list[str]:
    """Return the problems with who engages the specialist."""
    problems: list[str] = []
    engagers = {a for a, b in rels if b == specialist}
    if agent in engagers:
        problems.append("specialist: the commit agent engages the specialist (it runs at depth 1)")
    if not engagers or not engagers <= {routes[r] for r in ENGAGERS}:
        problems.append(f"specialist: engaged by {sorted(engagers)}, not by the depth-0 callers")
    return problems


def _duty_problems(nodes: dict[str, tuple[str, str]], agent: str, step: str) -> list[str]:
    """Return the duties the agent and step nodes fail to state."""
    problems: list[str] = []
    duties = {agent: ("message", "mechanical fix", "relays"), step: ("Staging", "checks", "branch refusal", "answer")}
    for nid, words in duties.items():
        problems += [f"duty: {nodes[nid][0]} does not state '{w}'" for w in words if w not in nodes[nid][1]]
    return problems


def check_topology(text: str) -> list[str]:
    """Return every way the drawn topology departs from BO-4500a-5-ix."""
    nodes, rels = parse(text)
    found = {k: _find(nodes, k) for k in ("commit agent", "commit_changes.py", "git", "COMMIT-ANSWER", "Project checks",
                                          "serialisation guard", "remedy_handoff.py", "Specialist")}
    problems = [f"node: no single node labelled '{k}'" for k, v in found.items() if v is None]
    if problems:
        return problems
    named = {k: v for k, v in found.items() if v is not None}
    agent, step, block = named["commit agent"], named["commit_changes.py"], named["COMMIT-ANSWER"]
    routes = {r: _find(nodes, r) for r in ROUTES}
    problems += [f"route: {r} not drawn" for r, i in routes.items() if i is None]
    problems += _route_problems(routes, rels, agent, step, block)
    problems += _step_problems(nodes, rels, named)
    problems += _specialist_problems(rels, routes, agent, named["Specialist"])
    problems += _duty_problems(nodes, agent, step)
    return problems


def related_code(text: str) -> list[str]:
    """Return the entries of the frontmatter related_code list."""
    front = _FM_RE.match(text)
    paths: list[str] = []
    in_list = False
    for line in (front.group(1) if front else "").splitlines():
        if line.startswith("related_code:"):
            in_list = True
        elif in_list and line.startswith("  - "):
            paths.append(line[4:].strip())
        elif in_list:
            break
    return paths


def test_six_routes_reach_the_step_only_through_the_commit_agent():
    # covers: BO-4500a-5-ix
    # angle: criterion
    """Wrong versions caught: a route missing; a route with no edge to the commit agent; a route
    drawn straight to the step or to git; the step not using the checks, guard or remedy builder;
    the commit agent engaging the specialist; a route drawn as a COMMIT-ANSWER consumer, or the
    block not marked as frozen by ADR-086; a checker that passes because it parsed nothing."""
    path = diagram_path()
    text = path.read_text(encoding="utf-8")
    assert check_topology(text) == []
    nodes, rels = parse(text)
    assert len(nodes) >= 15 and len(rels) >= 14  # the real diagram was parsed

    adopted = text.replace('Rel(step, git,', 'Rel(r_fl, ca_block, "reads the envelope with")\n    Rel(step, git,', 1)
    assert any("fast-lane-ship.js drawn as a COMMIT-ANSWER consumer" in p for p in check_topology(adopted))

    unmarked = text.replace("new adoptions frozen, ADR-086 §7.1", "shared block", 1)
    assert any("frozen by ADR-086" in p for p in check_topology(unmarked))

    bypass = text.replace('Rel(step, git,', 'Rel(r_fl, git, "commits directly")\n    Rel(step, git,', 1)
    assert any("r_fl -> git bypasses the step" in p for p in check_topology(bypass))

    no_agent = text.replace('Rel(r_qf, agent, "dispatches with a path list")', "", 1)
    assert any("quick-fix.js has no connection" in p for p in check_topology(no_agent))

    direct = text.replace('Rel(r_plan, agent,', 'Rel(r_plan, step,', 1)
    assert any("plan-feature.js connects to the step" in p for p in check_topology(direct))

    no_guard = text.replace('Rel(step, guard, "before staging")', "", 1)
    assert any("serialisation guard" in p for p in check_topology(no_guard))

    agent_spawns = text.replace('Rel(r_bf, specialist,', 'Rel(agent, specialist,', 1)
    assert any("commit agent engages" in p for p in check_topology(agent_spawns))

    no_commit_js = text.replace('"commit.js (/commit)"', '"slash route"', 1)
    assert any("commit.js not drawn" in p for p in check_topology(no_commit_js))


def test_diagram_is_linked_and_its_code_paths_exist():
    # covers: BO-4500a-5-ix
    # angle: discrimination
    """Wrong versions caught: a related_code path that does not exist; the shared-block diagram
    not linking back; the component page not listing the diagram among its children."""
    path = diagram_path()
    text = path.read_text(encoding="utf-8")
    paths = related_code(text)
    assert len(paths) >= 10
    assert [p for p in paths if not (_REPO_ROOT / p).exists()] == []
    assert "templates/scripts/commit_guardian/remedy_handoff.py" in paths
    assert path.name in SHARED_BLOCK_DIAGRAM.read_text(encoding="utf-8")
    assert f"docs/architecture/diagrams/{path.name}" in COMPONENT_PAGE.read_text(encoding="utf-8").split("---")[1]
