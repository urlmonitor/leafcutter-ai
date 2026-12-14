"""BO-2000g-2-i -- ``not-a-signoff`` is comment text only.

The value ``feedback-id: (not-a-signoff)`` (defined by BO-2000g-2 in the signoff skill) must never become a
feedback writer, a category, or a sentinel that submission honours. This file guards an ABSENCE, so most of its
tests are green at the baseline; each one is paired with a positive control that proves it can fail.

Real-artifact notes: both categories files are read from disk and parsed with ``yaml.safe_load``; the submission
tests run the real ``templates/scripts/feedback/submit_feedback.py`` from a copied layout (``_inf_500d_4_helpers``)
against a declared sink inside ``tmp_path``. No build.py is spawned.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from unit_tests.feedback import _inf_500d_4_helpers as h

REPO_ROOT = Path(__file__).resolve().parents[2]
COPIES = {
    "source": REPO_ROOT / "config" / "feedback_categories.yaml",
    "template": REPO_ROOT / "templates" / "config" / "feedback_categories.yaml",
}
VALUE = "not-a-signoff"

# Baseline: every category's allowed_writers on origin/main commit 3431ba28b (just before BO-2000g-2 landed).
# A later change that edits writers on purpose updates this table in the same change.
_BROAD = [
    "architect-review", "python-coder", "test-writer", "documentation-expert", "pr-reviewer", "commit",
    "pull-request", "sql-coder", "test-runner", "status-checker", "adr-author", "architecture-diagram-author",
    "explanation-author", "how-to-author", "reference-author", "user-surface-smoker", "documentation-verifier",
    "live-surface-tester", "ac-validator", "ac-fulfillment-gate", "frontend-coder", "llm-expert",
    "restructuring-specialist", "change-scope-reviewer",
]
_SUPERVISORS = ["epic-supervisor", "ticket-supervisor"]
BASELINE_COMMIT = "3431ba28b"
BASELINE: dict[str, list[str]] = {
    "complete": _BROAD,
    "knowledge-gap": _BROAD,
    "quality-concern": ["pr-reviewer", "architect-review"],
    "tooling-issue": _BROAD + _SUPERVISORS,
    "convention-ambiguity": _BROAD + _SUPERVISORS,
    "blocker": _BROAD + _SUPERVISORS,
    "subagent-quality": _SUPERVISORS,
    "success-pattern": _BROAD,
    "process-finding": ["hook"],
}


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _registered_value_offences(data: dict) -> list[str]:
    """Where ``not-a-signoff`` is a category id or an allowed writer."""
    found = []
    for cat in data["categories"]:
        if cat["id"] == VALUE:
            found.append(f"category id {cat['id']!r}")
        if VALUE in cat["allowed_writers"]:
            found.append(f"writer in category {cat['id']!r}")
    return found


def _writer_drift(data: dict) -> list[str]:
    """Differences between the copy's allowed_writers and the recorded baseline (sorted, so duplicates count)."""
    live = {cat["id"]: sorted(cat["allowed_writers"]) for cat in data["categories"]}
    drift = [f"category set differs: {sorted(set(live) ^ set(BASELINE))}"] if set(live) != set(BASELINE) else []
    for cat_id, expected in BASELINE.items():
        if cat_id in live and live[cat_id] != sorted(expected):
            added = sorted(set(live[cat_id]) - set(expected))
            removed = sorted(set(expected) - set(live[cat_id]))
            drift.append(f"{cat_id}: added {added} removed {removed}")
    return drift


# ---------------------------------------------------------------------------
# the two categories files
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("copy_name", sorted(COPIES))
def test_not_a_signoff_is_no_writer_and_no_category_in_either_copy(copy_name):
    # covers: BO-2000g-2-i
    # angle: discrimination
    """Each copy, parsed on its own, registers ``not-a-signoff`` as neither writer nor category."""
    data = _load(COPIES[copy_name])
    assert len(data["categories"]) == len(BASELINE), f"{copy_name}: parsed an unexpected category count"
    assert _registered_value_offences(data) == [], f"{copy_name} copy registers {VALUE}"
    # Controls: the checker really sees the two wrong versions, in a copy of this very file's parse.
    as_writer = copy.deepcopy(data)
    as_writer["categories"][0]["allowed_writers"].append(VALUE)
    assert _registered_value_offences(as_writer) == [f"writer in category {data['categories'][0]['id']!r}"]
    as_category = copy.deepcopy(data)
    as_category["categories"].append({"id": VALUE, "allowed_writers": ["hook"]})
    assert _registered_value_offences(as_category) == [f"category id {VALUE!r}"]


@pytest.mark.parametrize("copy_name", sorted(COPIES))
def test_neither_categories_copy_contains_the_text_not_a_signoff(copy_name):
    # covers: BO-2000g-2-i
    # angle: discrimination
    """The raw text of each copy (comments included) never contains ``not-a-signoff``."""
    text = COPIES[copy_name].read_text(encoding="utf-8")
    assert "DECISION HISTORY" in text, f"{copy_name}: read the wrong text, comments are expected in it"
    assert VALUE not in text, f"{copy_name} copy mentions {VALUE}, documenting a sentinel (INF-100c-5-ii)"
    assert VALUE in text + "\n#   (not-a-signoff) as a writer value", "control: the substring check can see a comment"
    # A parsed-values-only check would miss this one: a comment is not YAML data.
    assert VALUE not in yaml.safe_dump(yaml.safe_load(text + "\n# (not-a-signoff) sentinel\n"))


@pytest.mark.parametrize("copy_name", sorted(COPIES))
def test_every_categorys_allowed_writers_match_the_recorded_baseline(copy_name):
    # covers: BO-2000g-2-i
    # angle: discrimination
    """allowed_writers equals the baseline per category; ticket-supervisor's four existing categories stay four."""
    data = _load(COPIES[copy_name])
    hint = f"update BASELINE (commit {BASELINE_COMMIT}) in the same change if writers changed on purpose"
    assert _writer_drift(data) == [], f"{copy_name}: allowed_writers drifted from the baseline; {hint}"
    carrying = sorted(c["id"] for c in data["categories"] if "ticket-supervisor" in c["allowed_writers"])
    assert carrying == ["blocker", "convention-ambiguity", "subagent-quality", "tooling-issue"]
    # Controls: each named wrong version is seen.
    added_complete = copy.deepcopy(data)
    next(c for c in added_complete["categories"] if c["id"] == "complete")["allowed_writers"].append("ticket-supervisor")
    assert _writer_drift(added_complete) == ["complete: added ['ticket-supervisor'] removed []"]
    added_other = copy.deepcopy(data)
    next(c for c in added_other["categories"] if c["id"] == "quality-concern")["allowed_writers"].append("ticket-supervisor")
    assert _writer_drift(added_other) == ["quality-concern: added ['ticket-supervisor'] removed []"]
    removed = copy.deepcopy(data)
    next(c for c in removed["categories"] if c["id"] == "blocker")["allowed_writers"].remove("commit")
    assert _writer_drift(removed) == ["blocker: added [] removed ['commit']"]


# ---------------------------------------------------------------------------
# the real submission entry point
# ---------------------------------------------------------------------------

def _layout(tmp_path: Path):
    """A copied deployed layout, a declared sink and a confined TMPDIR. Returns (project, out_root, cwd, tmpdir, sink)."""
    project = tmp_path / "wt"
    project.mkdir(parents=True)
    out_root = h.deploy_install(project)
    h.declare(out_root)
    sink = Path(h.read_declaration(out_root)["operational_log_root"]) / "feedback.jsonl"
    assert project in sink.parents, "the declared sink must live inside the temporary project"
    cwd = project / "work"
    cwd.mkdir()
    tmpdir = tmp_path / "tmpdir"
    tmpdir.mkdir(parents=True)
    return project, out_root, cwd, tmpdir, sink


def _masked(proc, value: str) -> str:
    """The refusal text with the offending value masked and the closest-match hint dropped.

    The 'Did you mean' hint is difflib's guess from the value's spelling: it differs between any two unknown
    values without any special-casing, so it is removed from both sides of the comparison.
    """
    text = "\n".join(h.refusal_lines(proc)).replace(value, "<VALUE>")
    return re.sub(r" Did you mean '[^']*'\?", "", text)


def _assert_refused_like_control(tmp_path, field: str, control: str):
    project, out_root, cwd, tmpdir, sink = _layout(tmp_path)
    before = h.snapshot(project)
    # ``field`` names a submit_args keyword (phase / category); Any keeps mypy from matching it to env_extra.
    probe: dict[str, Any] = {field: VALUE}
    control_args: dict[str, Any] = {field: control}
    refused = h.submit(out_root, cwd, tmpdir, **probe)
    ctrl = h.submit(out_root, cwd, tmpdir, **control_args)
    assert ctrl.returncode != 0, f"control {field}={control!r} must itself be refused: {ctrl.stderr!r}"
    assert refused.returncode == ctrl.returncode, f"exit differs: {refused.returncode} vs {ctrl.returncode}"
    assert refused.stdout == "" and ctrl.stdout == "", f"a refusal printed on stdout: {refused.stdout!r}"
    assert h.snapshot(project) == before and not sink.exists(), "a refused run wrote something into the project"
    assert _masked(refused, VALUE) == _masked(ctrl, control), (
        f"{VALUE} as {field} is refused differently from {control!r}:\n{refused.stderr!r}\nvs\n{ctrl.stderr!r}")
    assert len(h.refusal_lines(refused)) >= 1, "the refusal must say something on stderr"


def test_submission_refuses_not_a_signoff_like_any_other_unregistered_value(tmp_path):
    # covers: BO-2000g-2-i
    # angle: discrimination
    """Four real runs: not-a-signoff as phase and as category, each beside a control unregistered value."""
    _assert_refused_like_control(tmp_path / "phase", "phase", "ghost-agent")
    _assert_refused_like_control(tmp_path / "category", "category", "no-such-category")


def test_submit_feedback_entry_point_is_live_in_the_copied_layout(tmp_path):
    # covers: BO-2000g-2-i
    # angle: reachability
    """A registered writer and category succeed in the same copied layout, so the refusals come from validation."""
    _, out_root, cwd, tmpdir, _ = _layout(tmp_path)
    proc = h.submit(out_root, cwd, tmpdir, phase="python-coder", category="complete")
    assert proc.returncode == 0, f"the control submission failed, the layout is broken: {proc.stderr!r}"
    assert re.match(h.FEEDBACK_ID_RE, proc.stdout.strip()), f"no feedback id printed: {proc.stdout!r}"


def test_control_submission_record_is_read_back_from_the_declared_sink(tmp_path):
    # covers: BO-2000g-2-i
    # angle: real_artifact
    """The control run's record is read back from the real declared sink, so 'no record' above is not vacuous."""
    project, out_root, cwd, tmpdir, sink = _layout(tmp_path)
    proc = h.submit(out_root, cwd, tmpdir, phase="python-coder", category="complete")
    assert proc.returncode == 0, proc.stderr
    records = h.read_records(sink)
    assert [r["feedback_id"] for r in records] == [proc.stdout.strip()], "exactly one record, the printed id"
    assert project in sink.parents
