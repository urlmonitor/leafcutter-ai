"""
MODULE: test_ci_data_only_changes
GOAL: Prove the data-only CI path: scripts/ci/data_only_changes.py classifies a
    pull request as data-only only when every changed file is a listed data
    file, fails closed to code otherwise, lists the guard tests plus the tests
    covering a changed AC, and ci.yml wires the jobs so the required
    "Test suite (pytest)" check still fails whenever the matching suite did not
    pass.
ARCHITECTURE: Pure-function tests over the classifier, real temporary git
    repositories for the diff and AC-id paths, and structural assertions over
    .github/workflows/ci.yml (the runtime half is proven by the PR's own CI run).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml

from scripts.ci import data_only_changes as doc

REPO_ROOT = Path(__file__).resolve().parents[2]
CI_YAML = REPO_ROOT / ".github" / "workflows" / "ci.yml"


@pytest.fixture(scope="module")
def config() -> dict:
    """The committed data-only config."""
    return doc.load_config()


@pytest.fixture(scope="module")
def jobs() -> dict:
    """The jobs mapping of ci.yml."""
    return yaml.safe_load(CI_YAML.read_text(encoding="utf-8"))["jobs"]


def _git(repo: Path, *args: str) -> str:
    """Run git in *repo* with a fixed identity and return stdout."""
    cmd = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def _repo_with_base(tmp_path: Path, files: dict[str, str]) -> Path:
    """A git repo whose first commit (tagged `base`) holds *files*."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "tag", "base")
    return repo


# ---------------------------------------------------------------- classify


@pytest.mark.parametrize(
    "changed",
    [
        ["docs/acceptance-criteria/x/ACS-1.yaml"],
        ["docs/known-issues/commit-guardian.md", "changelogs/2026-12-22-x.md"],
        ["docs/product-truth/flows/a.flow.json", "docs/product-truth/mockups/a.html"],
        ["tickets/01_todo/T.md", "tickets/01_todo/.gitkeep"],
        # The PR #1553 shape: ACs plus the derived files and ADRs that ride along.
        [
            "docs/acceptance-criteria/decision-kernel/DK-1000.yaml",
            "docs/INDEX.md",
            "docs/product-truth/index.json",
            "docs/architecture/adrs/ADR-084-langgraph-is-the-orchestration-runtime.md",
            "docs/architecture/adrs/amendments/ADR-084/amendment-2-x.md",
        ],
    ],
)
def test_data_files_only_are_data_only(changed: list[str], config: dict) -> None:
    """Only listed data files: no code, the shards may be skipped."""
    assert doc.classify(changed, config).code is False


@pytest.mark.parametrize(
    "changed",
    [
        ["docs/known-issues/a.md", "scripts/build.py"],
        ["templates/agents/commit.md"],
        ["docs/product-truth/schemas/flow.schema.json"],
        ["docs/product-truth/scripts/validate_product_truth.py"],
        ["docs/acceptance-criteria/sneaky.py"],
        [".github/workflows/ci.yml"],
        ["docs/how-to/get-a-workspace.md"],
        # Exact data files are exact: a neighbour of the same name is not one.
        ["docs/INDEX.md.bak.md"],
        ["docs/product-truth/index.schema.json"],
        ["docs/architecture/diagrams/c4.md"],
        ["docs/architecture/adrs/tool.py"],
    ],
)
def test_any_other_file_is_code(changed: list[str], config: dict) -> None:
    """Shipped markdown, schemas, scripts, workflows and other docs all count as code."""
    verdict = doc.classify(changed, config)
    assert verdict.code is True
    assert any("code file" in reason for reason in verdict.reasons)


@pytest.mark.parametrize("changed", [None, []])
def test_unknown_or_empty_diff_fails_closed_to_code(changed: list[str] | None, config: dict) -> None:
    """A diff git could not produce, or an empty one, runs the whole suite."""
    assert doc.classify(changed, config).code is True


def test_ac_flag_follows_the_ac_store(config: dict) -> None:
    """`ac` is true exactly when an AC record changed (logged for the reader of the job)."""
    assert doc.classify(["docs/acceptance-criteria/a/B-1.yaml"], config).ac is True
    assert doc.classify(["docs/known-issues/a.md"], config).ac is False


def test_non_pull_request_event_is_code(tmp_path: Path) -> None:
    """A push to main always runs everything."""
    out = tmp_path / "out"
    assert doc.main(["classify", "--event", "push", "--github-output", str(out)]) == 0
    assert out.read_text(encoding="utf-8").splitlines() == ["code=true", "ac=true", "selftest=false"]


def test_changing_the_guard_machinery_sets_selftest(config: dict) -> None:
    """Editing the guard list or ci.yml runs the data guards beside the shards."""
    for path in ("scripts/ci/data_only_changes.json", ".github/workflows/ci.yml"):
        verdict = doc.classify([path], config)
        assert verdict.code is True
        assert verdict.selftest is True
    assert doc.classify(["scripts/build.py"], config).selftest is False


# ---------------------------------------------------------------- git diff


def test_rename_out_of_a_code_folder_counts_as_code(tmp_path: Path, config: dict) -> None:
    """--no-renames: moving scripts/x.md into a data folder still lists scripts/x.md."""
    repo = _repo_with_base(tmp_path, {"scripts/x.md": "# a\n" * 20})
    (repo / "docs" / "known-issues").mkdir(parents=True)
    _git(repo, "mv", "scripts/x.md", "docs/known-issues/x.md")
    _git(repo, "commit", "-q", "-m", "move")
    changed = doc.changed_files("base", repo)
    assert changed is not None
    assert "scripts/x.md" in changed
    assert doc.classify(changed, config).code is True


def test_git_failure_returns_none(tmp_path: Path) -> None:
    """An unreachable base is reported as None, which classify turns into code."""
    repo = _repo_with_base(tmp_path, {"a.txt": "a"})
    assert doc.changed_files("no-such-ref", repo) is None


# ---------------------------------------------------------------- guard tests


def test_every_listed_guard_test_exists(config: dict) -> None:
    """A stale guard node would fail every data-only PR; catch it here first."""
    for entry in config["guard_tests"]:
        path, _, rest = entry["node"].partition("::")
        assert (REPO_ROOT / path).exists(), f"guard test {entry['node']} does not exist"
        assert entry.get("why"), f"guard test {entry['node']} has no reason"
        source = (REPO_ROOT / path).read_text(encoding="utf-8") if rest else ""
        for part in rest.split("::") if rest else []:
            assert re.search(rf"^\s*(class|def) {re.escape(part)}\b", source, re.MULTILINE), (
                f"guard node {entry['node']}: {part} is not defined in {path}"
            )


def test_tests_covering_a_changed_ac_are_added(tmp_path: Path, config: dict) -> None:
    """Changed AC (by its id: field) -> the test file whose covers tag names it is listed."""
    repo = _repo_with_base(
        tmp_path,
        {
            "docs/acceptance-criteria/c/file-name.yaml": "id: ZZ-900a-1\nwork_status: todo\n",
            "unit_tests/test_hit.py": "def test_a():\n    # covers: ZZ-900a-1\n    pass\n",
            "unit_tests/test_miss.py": "def test_b():\n    # covers: ZZ-901\n    pass\n",
        },
    )
    (repo / "docs/acceptance-criteria/c/file-name.yaml").write_text(
        "id: ZZ-900a-1\nwork_status: done\n", encoding="utf-8"
    )
    _git(repo, "commit", "-q", "-am", "done")
    changed = doc.changed_files("base", repo) or []
    ids = doc.changed_ac_ids(changed, config, "base", repo)
    assert ids == {"ZZ-900a-1"}
    assert doc.covering_test_files(ids, repo) == ["unit_tests/test_hit.py"]


def test_deleted_ac_is_read_at_base(tmp_path: Path, config: dict) -> None:
    """A removed AC record still names its id, read from the base commit."""
    repo = _repo_with_base(tmp_path, {"docs/acceptance-criteria/c/gone.yaml": "id: ZZ-902\n"})
    _git(repo, "rm", "-q", "docs/acceptance-criteria/c/gone.yaml")
    _git(repo, "commit", "-q", "-m", "retire")
    changed = doc.changed_files("base", repo) or []
    assert doc.changed_ac_ids(changed, config, "base", repo) == {"ZZ-902"}


def test_guard_nodes_never_run_a_file_twice(config: dict) -> None:
    """A covering file that is also a fixed guard replaces the narrower node."""
    covering = ["unit_tests/commit_guardian/test_ge_122e_3.py", "unit_tests/test_x.py"]
    nodes = doc.guard_nodes(config, covering)
    assert not any(n.startswith("unit_tests/commit_guardian/test_ge_122e_3.py::") for n in nodes)
    assert nodes.count("unit_tests/commit_guardian/test_ge_122e_3.py") == 1
    assert "unit_tests/test_x.py" in nodes


# ---------------------------------------------------------------- ci.yml wiring


def _needs(job: dict) -> list[str]:
    """A job's needs as a list."""
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else list(needs)


def test_shards_run_only_for_code(jobs: dict) -> None:
    """The eight shards depend on `changes` and run only when it says code."""
    shard = jobs["test-shard"]
    assert "changes" in _needs(shard)
    assert "needs.changes.outputs.code == 'true'" in str(shard.get("if", ""))


def test_data_guards_run_only_for_data_only(jobs: dict) -> None:
    """The data-guard job runs when the shards do not (or on a selftest), in strict AC mode."""
    guard = jobs["data-guards"]
    assert "changes" in _needs(guard)
    assert "needs.changes.outputs.code == 'false'" in str(guard.get("if", ""))
    assert "needs.changes.outputs.selftest == 'true'" in str(guard.get("if", ""))
    runs = [s for s in guard["steps"] if "pytest" in str(s.get("run", ""))]
    assert len(runs) == 1
    assert str(runs[0].get("env", {}).get("AC_ENFORCE_STRICT")) == "1"
    assert "guard-tests" in " ".join(str(s.get("run", "")) for s in guard["steps"])


def test_required_aggregator_checks_every_branch(jobs: dict) -> None:
    """`Test suite (pytest)` reads the classifier, the shards and the data guards."""
    agg = jobs["test"]
    assert {"changes", "test-shard", "data-guards"} <= set(_needs(agg))
    script = " ".join(str(s.get("run", "")) for s in agg["steps"])
    for token in (
        "needs.changes.result",
        "needs.changes.outputs.code",
        "needs.changes.outputs.selftest",
        "needs.test-shard.result",
        "needs.data-guards.result",
    ):
        assert token in script, f"aggregator never reads {token}"


def test_done_proof_is_not_gated_by_the_classifier(jobs: dict) -> None:
    """Proof-of-done stays unconditional on every PR (TQ-600a-13-xxiv)."""
    assert "if" not in jobs["done-proof"]
    assert "changes" not in _needs(jobs["done-proof"])


def test_changes_job_classifies_with_full_history(jobs: dict) -> None:
    """The classifier needs the merge base, so its checkout is not shallow."""
    changes = jobs["changes"]
    checkout = changes["steps"][0]
    assert checkout.get("with", {}).get("fetch-depth") == 0
    run = " ".join(str(s.get("run", "")) for s in changes["steps"])
    assert "scripts.ci.data_only_changes classify" in run
    assert set(changes.get("outputs", {})) == {"code", "selftest"}
