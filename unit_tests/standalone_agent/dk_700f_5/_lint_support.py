"""Shared helpers for the DK-700f-5 BA draft/lint/correction loop tests (not a test module).

THE CONTRACT THE TESTS PIN (names the coder must provide):

kernel/standalone_agent/ba_lint/ac_snapshot.py
    ScopeBreach(Exception)  -- .offending: list of {"id": str, "rule": str}
    open_snapshot(workspace, *, base, install_root, scope) -> context manager yielding a snapshot
        .root: Path              throwaway complete copy of the store at ``base`` (removed on exit)
        .occupied_ids: set[str]  every id present in the store at ``base``
        .stage(drafts) -> staged   drafts is {filename: YAML text}; applies the parent repairs;
                                   staged.files = repo-relative POSIX paths of the staged diff,
                                   staged.repairs = the repair manifest entries
    ``scope`` = {"allowed_parents": [...], "allowed_components": [...], "allowed_id_prefixes": [...]}

kernel/standalone_agent/ba_lint/ba_lint_loop.py
    run_ba_lint_loop(assignment, *, workspace, install_root, output_dir, evidence_dir, base, scope,
                     provider="scripted") -> run with .disposition and .rounds (list of dict)
    Dispositions: accepted, rejected-with-evidence, stopped-checker-failure, stopped-scope-breach,
        stopped-empty-diff.
    Round dict: round_index, kind ("draft"|"correction"|"replay"), invocation_id,
        input_fingerprint, checks [{check_name, verdict, exit_code, records_checked,
        scope_asserted}], diagnostics [{record_id, check, rule, remedy}], usage, disposition,
        staged_files; a scope stop adds offending [{id, rule}] and staged_diff_file_count.
    Each round is written to evidence_dir/round-<round_index>.json. Calling again with the same
    evidence_dir after an interrupted write replays that run.
    Accepted batch: the YAML files plus repair-manifest.json in output_dir.
    Checkers run from install_root (scripts/ac_store/requirement_rule_check.py and the six
    scripts/commit_guardian/check_ac_*.py); the specialist call goes through
    kernel.standalone_agent.runner.run_provider (looked up at call time).
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from unit_tests.standalone_agent._graph_support import fresh_workspace, read_assignment, run_direct

SCOPE = {
    "allowed_parents": ["UXP-920a"],
    "allowed_components": ["ux-prototyping"],
    "allowed_id_prefixes": ["UXP-920a-"],
}
STORE = "docs/acceptance-criteria/ux-prototyping/UXP-920-plant-availability"
BATCH = ["UXP-920a-1-i.yaml", "UXP-920a-1.yaml"]
STAGED = sorted([f"{STORE}/{name}" for name in BATCH] + [f"{STORE}/UXP-920a.yaml"])
HOOKS = ("check-ac-schema", "check-ac-tree-limits", "check-ac-governance",
         "check-ac-parent-covered-by", "check-ac-circular-deps", "check-ac-pattern-refs")
CHECKS = {"requirement_rule_check", *HOOKS}
#: Stated here, not imported from the loop, so that an altered loop cannot move it.
CALL_BUDGET = 2
#: The invocations seen since the last run_loop started.
_RUN_INVOCATIONS: list = []


class Interrupted(BaseException):
    """A process-level interruption: no ``except Exception`` / ``except OSError`` absorbs it."""


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "-c", "core.autocrlf=false", "-c", "core.hooksPath=.no-hooks", *args],
        cwd=repo, capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def make_repo(tmp_path: Path, name: str = "consumer") -> tuple[Path, str]:
    """A git consumer built from the real eval fixture; returns (workspace, pinned base sha)."""
    workspace = fresh_workspace(tmp_path, name)
    git(workspace, "init", "-q")
    return workspace, commit_all(workspace, "base")


def commit_all(workspace: Path, message: str) -> str:
    git(workspace, "add", "-A")
    git(workspace, "commit", "-q", "-m", message)
    return git(workspace, "rev-parse", "HEAD")


def require_api(root: Path, tmp_path: Path, module: str):
    """Control row first (the existing direct path publishes the two real drafts), then require
    the new module so its absence is an assertion, not a bare import error."""
    control = fresh_workspace(tmp_path, "control")
    run_direct(root, control)
    assert sorted(p.name for p in (control / "direct").iterdir()) == BATCH, "control row"
    try:
        return __import__(f"kernel.standalone_agent.ba_lint.{module}", fromlist=["*"])
    except ImportError as exc:
        raise AssertionError(f"DK-700f-5 {module} is not implemented yet: {exc}") from None


def real_drafts(root: Path, tmp_path: Path) -> dict[str, str]:
    """The drafts exactly as the real writer serializes them."""
    workspace = fresh_workspace(tmp_path, "drafts")
    run_direct(root, workspace)
    return {p.name: p.read_text(encoding="utf-8") for p in (workspace / "direct").iterdir()}


def stale(proposals):
    """Pinned non-auto-repaired violation: a bare "." as the entire Then response."""
    for proposal in proposals:
        if proposal.data["id"] == "UXP-920a-1":
            lines = proposal.data["criteria"].split("\n")
            index = next(i for i, line in enumerate(lines) if line.lstrip().startswith("Then "))
            proposal.data["criteria"] = "\n".join([*lines[:index], "Then ."])
    return proposals


def renamed(new_id: str):
    def mutate(proposals):
        proposals[0].data["id"] = new_id
        object.__setattr__(proposals[0], "filename", f"{new_id}.yaml")
        return proposals[:1]
    return mutate


def nothing(proposals):
    return []


def script_specialist(monkeypatch, *mutations) -> list[dict]:
    """Wrap the REAL provider; call N applies mutations[N] (the last one repeats). Returns the calls.

    A call beyond the budget fails at once, so an unbounded loop fails instead of hanging."""
    from kernel.standalone_agent import runner

    real = runner.run_provider
    calls: list[dict] = []

    def scripted(*args, **kwargs):
        if not any(seen is args[1] for seen in _RUN_INVOCATIONS):
            _RUN_INVOCATIONS.append(args[1])
        if len(_RUN_INVOCATIONS) > CALL_BUDGET:
            raise AssertionError(f"more than {CALL_BUDGET} specialist calls in one run")
        result, proposals = real(*args, **kwargs)
        mutate = mutations[min(len(calls), len(mutations) - 1)] if mutations else None
        calls.append({"invocation": args[1], "seen": repr(args) + repr(kwargs)})
        if mutate is None:
            return result, proposals
        proposals = mutate(copy.deepcopy(proposals))
        payload = {"files": [p.filename for p in proposals]}
        return result.model_copy(update={"output_payload": payload}), proposals

    monkeypatch.setattr(runner, "run_provider", scripted)
    return calls


def run_loop(loop, root: Path, workspace: Path, base: str, **overrides):
    assignment = read_assignment(workspace)
    assignment.update(overrides)
    _RUN_INVOCATIONS.clear()
    return loop.run_ba_lint_loop(
        assignment, workspace=workspace, install_root=root, output_dir=workspace / "results",
        evidence_dir=workspace / "evidence", base=base, scope=copy.deepcopy(SCOPE),
        provider="scripted")


def published(workspace: Path) -> list[str]:
    out = workspace / "results"
    return sorted(p.name for p in out.iterdir()) if out.exists() else []


def evidence(workspace: Path) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((workspace / "evidence").glob("round-*.json"))]


def tree_hashes(directory: Path, *, skip: tuple[str, ...] = ()) -> dict[str, str]:
    """Hash every file (including .git/index, excluding git's other internals)."""
    hashes = {}
    for path in sorted(directory.rglob("*")):
        relative = path.relative_to(directory).as_posix()
        if not path.is_file() or relative.startswith(skip) or (
                relative.startswith(".git/") and relative != ".git/index"):
            continue
        hashes[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def copied_install(root: Path, tmp_path: Path) -> Path:
    """A private copy of the install, safe to break."""
    return shutil.copytree(root, tmp_path / "install" / ".leafcutter",
                           ignore=shutil.ignore_patterns("__pycache__"))


def stub_rule_check(root: Path, *, verdict: str, records_checked: int, exit_code: int,
                    records_to_commit: list[str] | None = None) -> None:
    report = json.dumps({"verdict": verdict, "records_checked": records_checked, "findings": [],
                         "records_to_commit": records_to_commit or [],
                         "location": "", "family_counts": {},
                         "before_state": {"given": True, "repairs_applied": False}})
    target = root / "scripts" / "ac_store" / "requirement_rule_check.py"
    assert target.is_file()
    target.write_text(f"import sys\nprint({report!r})\nsys.exit({exit_code})\n", encoding="utf-8")


def override_hook_result(monkeypatch, name: str, **fields) -> None:
    """Run the REAL hook, then report ``fields`` for it.

    The hook runner cannot produce these combinations itself; this feeds them to the verdict."""
    from kernel.standalone_agent.ba_lint import ac_lint

    real = ac_lint._hook

    def altered(hook_name, *args):
        result, diagnostics, fixable = real(hook_name, *args)
        if hook_name == name:
            result = {**result, **fields}
        return result, diagnostics, fixable

    monkeypatch.setattr(ac_lint, "_hook", altered)


def interrupt_second_publication(monkeypatch, output_dir: Path) -> list[Path]:
    """Let one artifact land in output_dir, then interrupt the process at the next one."""
    from kernel.standalone_agent import output

    real_link = output.os.link
    linked: list[Path] = []

    def link(src, dst, *args, **kwargs):
        if Path(dst).parent.resolve() != output_dir.resolve():
            return real_link(src, dst, *args, **kwargs)
        if linked:
            raise Interrupted("publication interrupted")
        real_link(src, dst, *args, **kwargs)
        linked.append(Path(dst))

    monkeypatch.setattr(output.os, "link", link)
    return linked
