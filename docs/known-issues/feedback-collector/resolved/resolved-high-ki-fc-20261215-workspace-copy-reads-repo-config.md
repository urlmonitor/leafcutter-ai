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
  - docs/acceptance-criteria/infrastructure/INF-500-operational-observability/INF-500d-4-xiii.yaml
---

# KI-FC-20261215-workspace-copy-reads-repo-config — the workspace copy of `submit_feedback.py` reads the repo's `config/`

> Index: [feedback-collector.md](../../feedback-collector.md).
> Filename severity is the three-level index bucket (`high`); the
> original grading is the `**Severity:**` line below.

- **Severity:** high. Every feedback record a phase agent submits from a package workspace is refused. The refusal is loud on stderr, but the agent records a `(submit-failed:…)` marker and moves on. The pre-drive location query reports the sink as fine.
- **Status:** **RESOLVED** (INF-500d-4-xiii, branch `feature/small-changes-collector`, 2026-12-15). All three writers (`submit_feedback.py`, `emit_event.py`, `inline_work_guard.py`) now tell a copy from a link: a script is a copy only when no link lies between the project root and the script, its top-level directory has no `config/`, and the project root is not itself an output root (one holding both `hooks/inline_work_guard.py` and `skills/agent-telemetry/scripts/emit_event.py`). Known leftover, low: a Gemini-only build (`platforms.claude: false` in `skills_config.json`, undocumented) has neither file directly under O, so a writer run directly from O with O's declaration missing is treated as a copy rooted at O. The only effect seen without a contrived nested install is `submit_feedback`'s reason line (`destination-unwritable` instead of `facility-unavailable`); accepting the `gemini/` pair as the mark would close it. Only a copy looks for `<P>/*/config/knowledge_sink.json`; exactly one regular-file candidate wins, none or several keep today's refusal or warning. Linked layouts and runs from the install resolve exactly as before. Tests: `unit_tests/feedback/test_inf_500d_4_xiii_copied_install.py`. Not addressed here: the readiness-check gap (last bullet of the fix direction) and the feedback readers, owned by INF-500d-4-v.
- **Occurrences:** 1 (leafcutter-ai, 2026-12-15) · **First seen:** 2026-12-15 · **Last seen:** 2026-12-15
- **Where:** `templates/scripts/feedback/submit_feedback.py` (deployed `.leafcutter/scripts/feedback/submit_feedback.py`): `_find_config_root()` (`:115-137`), `_CONFIG_DIR` (`:173`) and the sink lookup `feedback_sink.resolve_feedback_sink(_CONFIG_DIR.parent)` (`:413`). The instruction is `templates/skills/signoff/SKILL.md:180`. The shim install is `scripts/build_helpers.py` `install_shims()` (`:1385`), with `("scripts/feedback", "scripts/feedback")` in `shim_map` (`:96`).

## Mechanism

1. The signoff skill runs the script by a relative path from the workspace root: `python3 scripts/feedback/submit_feedback.py … 2>/tmp/feedback_err_<ticket_basename>_<agent_name>.txt` (`SKILL.md:180`).
2. In the package repo, `scripts/feedback/` is not tracked (`git ls-files scripts/feedback` is empty). The build is meant to put a shim there that points into `.leafcutter/scripts/feedback/`. The main checkout has that shim: `/home/henzeh/projects/leafcutter/leafcutter-ai/scripts/feedback -> ../.leafcutter/scripts/feedback`.
3. In workspaces made by the workspace maker, `scripts/feedback/` is a real directory holding a byte-identical copy (32789 bytes in both places in `feature/small-changes-collector`). `.claude/agents`, `.claude/skills` and the other shim locations are real directories too. So the shims were installed as copies, not symlinks. This is by design. The maker runs its install build with `LEAFCUTTER_SHIM_STRATEGY=copy` and `LEAFCUTTER_SHIM_KEEP_LINKS=1` (`templates/scripts/worktree_readiness.py:81`). That variable overrides the config (`scripts/build_shim_env.py:39`), so `install_shims()` copies. BO-4300b-4 requires every installed tool in a workspace to be an ordinary file or folder, never a link, following decision 2 of `docs/analysis/2026-09-25-worktree-isolation-decision-memo.md`. Under `shim_strategy: auto`, consumer installs also fall back to copies wherever symlinks fail.
4. `_find_config_root()` uses the invoked path only when its `parents[2]` is named `.leafcutter`. For the copy, `parents[2]` is the workspace root, so the function falls through to `Path(__file__).resolve().parents[2] / "config"`, which is `<workspace>/config`.
5. `<workspace>/config/knowledge_sink.json` does not exist, because the build writes the declaration to `<workspace>/.leafcutter/config/knowledge_sink.json`. The sink lookup refuses the declaration as absent. INF-100c-2-4 gave the categories file a second candidate path, but its DECISION HISTORY entry says the sink lookup was left unchanged (`:631-632`).
6. The pre-drive check runs `.leafcutter/scripts/knowledge/sink_resolution.py --print-location feedback`. That copy sits inside `.leafcutter`, reads the real declaration and prints `/home/henzeh/projects/leafcutter/debugging/logs/feedback.jsonl` with exit 0. The log directory exists and is writable. So the check passes, and the writer the agents actually call still refuses.

## Seen

- 2026-12-15, `feature/ge123d-review-notes` workspace (since removed). An `architect-review` agent signing off GE-123d-3 recorded `feedback-id: (submit-failed:destination-unwritable:knowledge-gap)`. Its stderr file `/tmp/feedback_err_23_TICKET-20260831-GE-123d-3.md_architect-review.txt` reads: `[submit_feedback] ERROR: destination could not be written: the durable feedback location cannot be determined from the build-time declaration /home/henzeh/projects/leafcutter/leafcutter-ai-worktrees/feature/ge123d-review-notes/config/knowledge_sink.json (absent: no such file).` Note the path: `<workspace>/config/`, not `<workspace>/.leafcutter/config/`.
- On the same day, 14 of the 15 workspaces under `/home/henzeh/projects/leafcutter/leafcutter-ai-worktrees/` have `scripts/feedback` as a real directory. The exception is `epic/once-anamed-wrong-version-is-prepared-and`, where it is a symlink. A session ran a bare `build.py` there on 2026-12-14 at 23:26Z without the maker's environment, so that build used `auto` and made symlinks. Since BO-4300b-4-ii the maker's copy build keeps an existing link that already points at its own output (`build_shim_env.py:52-73`). The readiness check only inspects `.leafcutter`, `.pre-commit-config.yaml` and `.git/hooks` (`worktree_readiness.py:173`), so the links stay and the workspace still reports ready.
- **Two more scripts depend on the symlink in the same way** (worked out from the code, not run):
  - `templates/skills/agent-telemetry/scripts/emit_event.py:189` reads its declaration from `resolve().parents[3]`. Called as `.claude/skills/agent-telemetry/scripts/emit_event.py` (`agent-telemetry/SKILL.md:22`, `building-epics/SKILL.md`), that is `<ws>/.claude`, which has no config.
  - `templates/hooks/inline_work_guard.py:82` reads from `resolve().parents[1]`. Called as `.claude/hooks/inline_work_guard.py` from `.claude/settings.json`, that is again `<ws>/.claude`.
- The tracked package source `scripts/knowledge/sink_resolution.py` also refuses (`<ws>/config/knowledge_sink.json: absent`), but that is not this bug. It refuses the same way in the main checkout, and only the deployed copy under `.leafcutter/scripts/knowledge/` is meant to answer.
- The base is `origin/main` `32edc8e3c`. Only one ticket on main carries `submit-failed:destination-unwritable`, the GE-123d-3 sign-off above. Before INF-500d-3 (2026-11-16), markers carried no reason, so earlier occurrences cannot be told apart from other causes.
- Memory from 2026-10-25 records the same layout difference. In a workspace `scripts/feedback/` is a real copy, in CI it is a shim, and a `_find_config_root()` change that passed locally broke 6 tests in CI.

## Fix direction

- **Resolve the declaration the same way the location query does.** The writer and the location query should share one lookup, so they cannot disagree. Today the query reads `.leafcutter/config/` and the writer reads a directory derived from its own file location.
- **Or give the sink lookup a candidate list, as the categories file already has.** Try `.leafcutter/config/` under the project root as well as `parents[2]/config`, and print every path checked when none has a declaration.
- **Do not switch workspaces back to symlinks.** Copies are what BO-4300b-4 requires, and consumer installs get copies too wherever symlinks fail. The defect is in the scripts that find their install root by following a link, so fix all three of them in one change: `submit_feedback.py`, `emit_event.py` and `inline_work_guard.py`.
- **Do not hardcode `.leafcutter`.** `output_root` is configurable. Inject it at build time, splitting the `{{config.*}}` placeholder into concatenated pieces because `inject_config` rewrites whole literals. Or share one lookup with `sink_resolution`.
- **Separate small gap for the build owners:** the readiness check never inspects the shim paths, so a workspace built bare once keeps its symlinks for good.
- **Point the instruction at the deployed copy.** `SKILL.md:180` could call `.leafcutter/scripts/feedback/submit_feedback.py`, which resolves correctly in every layout seen. This is a workaround and does not close the class.
