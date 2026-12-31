"""BO-4500a-5-vi -- the autofix and epic-building skills point at the shared commit step
instead of carrying their own staging and commit recipes.

Test names are exactly those of the AC's test_spec (the fourth, the BO-210c-2 seam, lives
in unit_tests/build_orchestration/test_bo4500a_5_vi_bo210c2_against_the_step.py).

Every test reads the DEPLOYED skill copies (``<output_root>/skills/<name>/SKILL.md``) in the
shared reference layout, read-only (``shared_layout_reader``); no test here spawns a build.

RED BASELINE (expected, correct), each an assertion red because the text under test exists
and says the wrong thing today:
  * directs_commits_to_the_shared_step: neither deployed skill names commit_changes.py
    (precommit-autofix Step 5 stages with `git add -u` and re-commits; building-epics 5.6
    stages "all in scope" and runs `git commit`).
  * no_sweep_or_direct_commit_instruction: precommit-autofix's fenced `git add -u` and
    `git commit -m` examples, building-epics 5.6's "Stage-all-in-scope" heading and
    `git add <every-in-scope-path>` recipe.
  * names_no_missing_helper: section 5 names scripts/epic_lock.py, which no deployed layout
    contains.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

_UNIT_TESTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_UNIT_TESTS / "prompt_assembly"))

from _bo_2000g_12_support import _output_root, deployed_skill_files  # noqa: E402

_STEP = "commit_changes.py"
_BUDGET_KEY = "max_automated_fix_retries"

_FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.S)
_INLINE = re.compile(r"`([^`\n]+)`")
# A line that forbids or warns about the thing it names is not an instruction to do it.
_PROHIBITION = re.compile(r"\b(never|not|no|without|don't|do not|must not|forbidden|refuse[sd]?)\b", re.I)

_SWEEP_ADD = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?add\s+(?:-[Aau]\b|--all\b|--update\b|\.(?=\s|$|`|\)))")
_ANY_ADD = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?add\b")
_ANY_COMMIT = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?commit\b")
_ADD_U = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?add\s+(?:-u\b|--update\b)")
_IN_SCOPE = re.compile(
    r"stage[- ]all[- ]in[- ]scope|stage\s+every\s+(?:modified|changed|in-scope|path)|"
    r"all\s+(?:files\s+)?in\s+scope|\bre-?stag(?:e|ing)\b|stage\s+the\s+changed\s+files",
    re.I,
)
_INVOKE_COMMIT = re.compile(r"\b(?:run|invok\w*|call|execut\w*|retry)\s+(?:\w+\s+){0,3}`git\s+commit\b", re.I)


def _skill(layout: Path, name: str) -> str:
    files = deployed_skill_files(layout, name)
    assert files, f"no deployed {name} skill under {_output_root(layout)} (deploy-manifest gap?)"
    return files[0].read_text(encoding="utf-8")


def _section5(text: str) -> str:
    """The deployed building-epics section 5 (from its H2 to the next H2)."""
    match = re.search(r"^## §5 .*?(?=^## §6 )", text, re.S | re.M)
    assert match, "deployed building-epics has no '## §5' section"
    return match.group(0)


def _instruction_violations(text: str) -> list[str]:
    """Every staging / direct-commit instruction in *text* (empty when clean)."""
    hits: list[str] = []
    for block in _FENCE.findall(text):
        for line in block.splitlines():
            if _ANY_ADD.search(line) or _ANY_COMMIT.search(line):
                hits.append(f"fenced command: {line.strip()}")
    previous = ""
    for line in _FENCE.sub("", text).splitlines():
        # a prohibition may open on the previous line of the same sentence ("Never add\n a sweep (...)")
        excused = bool(_PROHIBITION.search(line) or _PROHIBITION.search(previous))
        previous = line
        if excused:
            continue
        if any(_SWEEP_ADD.search(code) for code in _INLINE.findall(line)) or _SWEEP_ADD.search(line):
            hits.append(f"sweep staging: {line.strip()}")
        if _IN_SCOPE.search(line):
            hits.append(f"all-in-scope staging: {line.strip()}")
        if _INVOKE_COMMIT.search(line):
            hits.append(f"direct commit: {line.strip()}")
    return hits


def _unresolved_helpers(layout: Path, section: str) -> tuple[list[str], list[str]]:
    """(resolved, missing) script paths named in *section*, resolved against the layout."""
    out_root = _output_root(layout)
    bases = (layout, out_root, layout / ".claude")
    resolved: list[str] = []
    missing: list[str] = []
    for token in sorted(set(re.findall(r"[\w./-]+\.(?:py|sh|js)(?![\w])", section))):
        rel = token.lstrip("/")
        if "/" in rel:
            found = any((base / rel).is_file() for base in bases)
        else:
            found = any(next(base.rglob(rel), None) for base in (out_root, layout / ".claude") if base.is_dir())
        (resolved if found else missing).append(token)
    return resolved, missing


@pytest.mark.shared_layout_reader
def test_skills_direct_commits_to_the_shared_step(shared_reference_layout: Path) -> None:
    # covers: BO-4500a-5-vi
    # angle: criterion
    """Each deployed skill directs the reader to record a commit through the shared step
    (commit_changes.py), and precommit-autofix states its retry budget by reference to the
    configured ceiling (max_automated_fix_retries) rather than as its own loop.

    Wrong version caught: the skills still stage and commit by hand and never mention the step.
    """
    autofix = _skill(shared_reference_layout, "precommit-autofix")
    epics_5 = _section5(_skill(shared_reference_layout, "building-epics"))
    assert _STEP in autofix, "deployed precommit-autofix never names the shared commit step"
    assert _BUDGET_KEY in autofix, f"deployed precommit-autofix does not state its budget by reference to {_BUDGET_KEY}"
    assert _STEP in epics_5, "deployed building-epics section 5 never names the shared commit step"


@pytest.mark.shared_layout_reader
def test_skills_contain_no_sweep_or_direct_commit_instruction(shared_reference_layout: Path) -> None:
    # covers: BO-4500a-5-vi
    # angle: discrimination
    """Neither deployed skill instructs git add -A / -u / ., all-in-scope staging, or a direct
    git commit.

    Wrong versions caught (each by its own assertion): keep precommit-autofix's `git add -u`
    (checked strictly, with no prohibition excuse, so rewording the line around it cannot hide
    it); keep building-epics 5.6's all-in-scope recipe; keep a fenced direct `git commit`.
    The detector is first run on known-bad and known-clean samples so it cannot pass vacuously.
    """
    bad = "```bash\ngit add -u\n```\nthen Stage-all-in-scope and run `git commit` now\n"
    clean = "Call `python3 .leafcutter/scripts/commit_changes.py --message-file m.txt a.py` once.\n"
    assert len(_instruction_violations(bad)) >= 3, "detector control: known-bad sample was not flagged"
    assert _instruction_violations(clean) == [], "detector control: known-clean sample was flagged"

    autofix = _skill(shared_reference_layout, "precommit-autofix")
    epics = _skill(shared_reference_layout, "building-epics")
    failures = []
    if _ADD_U.search(autofix):
        failures.append("precommit-autofix still instructs `git add -u`")
    failures += [f"precommit-autofix {h}" for h in _instruction_violations(autofix)]
    failures += [f"building-epics {h}" for h in _instruction_violations(epics)]
    assert not failures, "\n".join(failures)


@pytest.mark.shared_layout_reader
def test_building_epics_names_no_missing_helper(shared_reference_layout: Path) -> None:
    # covers: BO-4500a-5-vi
    # angle: failure
    """Every script path named in deployed building-epics section 5 exists in the deployed layout.

    Resolves each named path (not one known bad name); a control proves the resolver finds real
    helpers (section 5 names several that ship) and fails a made-up one.
    Wrong version caught: section 5 still promises scripts/epic_lock.py, which was never written.
    """
    layout = shared_reference_layout
    section = _section5(_skill(layout, "building-epics"))
    control_resolved, control_missing = _unresolved_helpers(layout, "run `scripts/no_such_helper_bo4500a5vi.py` first")
    assert control_missing == ["scripts/no_such_helper_bo4500a5vi.py"] and not control_resolved, "resolver control failed"
    resolved, missing = _unresolved_helpers(layout, section)
    assert len(resolved) >= 3, f"resolver found too few real helpers in section 5 (resolved: {resolved})"
    assert not missing, f"deployed building-epics section 5 names helpers absent from the deployed layout: {missing}"
