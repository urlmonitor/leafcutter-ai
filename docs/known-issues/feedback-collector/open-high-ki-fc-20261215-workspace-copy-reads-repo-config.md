---
title: "KI-FC-20261215-workspace-copy-reads-repo-config — in a package workspace, scripts/feedback is a real copy, so submit_feedback.py looks for the sink declaration in <workspace>/config and refuses every submission"
description: "high — The signoff skill tells phase agents to run python3 scripts/feedback/submit_feedback.py from the workspace root. In a package workspace made by the workspace maker, scripts/feedback is a real directory, not a shim into .leafcutter. _find_config_root() therefore resolves to <workspace>/config, which has no knowledge_sink.json, and the script refuses with destination-unwritable. The location query, run from .leafcutter, still prints the right sink with exit 0, so the pre-drive check passes and every phase-agent feedback record from the workspace is lost."
type: reference
category: reference
status: active
created: '2026-12-15'
last_updated: '2026-12-15'
components:
  - feedback_collector
  - build_pipeline
related_docs:
  - docs/known-issues/feedback-collector.md
  - docs/known-issues/README.md
  - docs/known-issues/feedback-collector/resolved/resolved-low-ki-fc-001.md
  - docs/known-issues/build-pipeline/open-high-ki-bp-20261116-tracked-sink-declaration-stays-stale.md
---

# KI-FC-20261215-workspace-copy-reads-repo-config — the workspace copy of `submit_feedback.py` reads the repo's `config/`

> Index: [feedback-collector.md](../feedback-collector.md).
> Filename severity is the three-level index bucket (`high`); the
> original grading is the `**Severity:**` line below.

- **Severity:** high. Every feedback record a phase agent submits from a package workspace is refused. The refusal is loud on stderr, but the agent records a `(submit-failed:…)` marker and moves on. The pre-drive location query reports the sink as fine.
- **Status:** open, no AC.
- **Occurrences:** 1 (leafcutter-ai, 2026-12-15) · **First seen:** 2026-12-15 · **Last seen:** 2026-12-15
- **Where:** `templates/scripts/feedback/submit_feedback.py` (deployed `.leafcutter/scripts/feedback/submit_feedback.py`): `_find_config_root()` (`:115-137`), `_CONFIG_DIR` (`:173`) and the sink lookup `feedback_sink.resolve_feedback_sink(_CONFIG_DIR.parent)` (`:413`). The instruction is `templates/skills/signoff/SKILL.md:180`. The shim install is `scripts/build_helpers.py` `install_shims()` (`:1385`), with `("scripts/feedback", "scripts/feedback")` in `shim_map` (`:96`).

## Mechanism

1. The signoff skill runs the script by a relative path from the workspace root: `python3 scripts/feedback/submit_feedback.py … 2>/tmp/feedback_err_<ticket_basename>_<agent_name>.txt` (`SKILL.md:180`).
2. In the package repo, `scripts/feedback/` is not tracked (`git ls-files scripts/feedback` is empty). The build is meant to put a shim there that points into `.leafcutter/scripts/feedback/`. The main checkout has that shim: `/home/henzeh/projects/leafcutter/leafcutter-ai/scripts/feedback -> ../.leafcutter/scripts/feedback`.
3. In workspaces made by the workspace maker, `scripts/feedback/` is a real directory holding a byte-identical copy (32789 bytes in both places in `feature/small-changes-collector`). `.claude/agents`, `.claude/skills` and the other shim locations are real directories too. So the shims were installed as copies, not symlinks. Why the build chose copies there is not yet known.
4. `_find_config_root()` uses the invoked path only when its `parents[2]` is named `.leafcutter`. For the copy, `parents[2]` is the workspace root, so the function falls through to `Path(__file__).resolve().parents[2] / "config"`, which is `<workspace>/config`.
5. `<workspace>/config/knowledge_sink.json` does not exist, because the build writes the declaration to `<workspace>/.leafcutter/config/knowledge_sink.json`. The sink lookup refuses the declaration as absent. INF-100c-2-4 gave the categories file a second candidate path, but its DECISION HISTORY entry says the sink lookup was left unchanged (`:631-632`).
6. The pre-drive check runs `.leafcutter/scripts/knowledge/sink_resolution.py --print-location feedback`. That copy sits inside `.leafcutter`, reads the real declaration and prints `/home/henzeh/projects/leafcutter/debugging/logs/feedback.jsonl` with exit 0. The log directory exists and is writable. So the check passes, and the writer the agents actually call still refuses.

## Seen

- 2026-12-15, `feature/ge123d-review-notes` workspace (since removed). An `architect-review` agent signing off GE-123d-3 recorded `feedback-id: (submit-failed:destination-unwritable:knowledge-gap)`. Its stderr file `/tmp/feedback_err_23_TICKET-20260831-GE-123d-3.md_architect-review.txt` reads: `[submit_feedback] ERROR: destination could not be written: the durable feedback location cannot be determined from the build-time declaration /home/henzeh/projects/leafcutter/leafcutter-ai-worktrees/feature/ge123d-review-notes/config/knowledge_sink.json (absent: no such file).` Note the path: `<workspace>/config/`, not `<workspace>/.leafcutter/config/`.
- On the same day, 14 of the 15 workspaces under `/home/henzeh/projects/leafcutter/leafcutter-ai-worktrees/` have `scripts/feedback` as a real directory. The exception is `epic/once-anamed-wrong-version-is-prepared-and`, where it is a symlink.
- The base is `origin/main` `32edc8e3c`. Only one ticket on main carries `submit-failed:destination-unwritable`, the GE-123d-3 sign-off above. Before INF-500d-3 (2026-11-16), markers carried no reason, so earlier occurrences cannot be told apart from other causes.
- Memory from 2026-10-25 records the same layout difference. In a workspace `scripts/feedback/` is a real copy, in CI it is a shim, and a `_find_config_root()` change that passed locally broke 6 tests in CI.

## Fix direction

- **Resolve the declaration the same way the location query does.** The writer and the location query should share one lookup, so they cannot disagree. Today the query reads `.leafcutter/config/` and the writer reads a directory derived from its own file location.
- **Or give the sink lookup a candidate list, as the categories file already has.** Try `.leafcutter/config/` under the project root as well as `parents[2]/config`, and print every path checked when none has a declaration.
- **Find out why maker workspaces get copies.** If the workspace build should use symlinks, the shim strategy decision in `install_shims()` / `build_shim_probe.resolve_effective_shim_strategy()` is where to look. The one epic workspace with a symlink shows that the outcome depends on how the workspace was built.
- **Point the instruction at the deployed copy.** `SKILL.md:180` could call `.leafcutter/scripts/feedback/submit_feedback.py`, which resolves correctly in every layout seen. This is a workaround and does not close the class.
