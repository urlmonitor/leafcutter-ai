---
title: "Leafcutter upstream bug report: defects that blocked a /plan-feature run in DIAGraph (2026-11-26)"
status: todo
components:
  - build_pipeline
created: 2026-11-30
depends_on: []
priority: high
requires_diagram: false
requires_adr: false
roadmap_phase: phase_1
advances_current_outcome: true
change_target: code
risk_surface: internal
tags:
  - plan-feature
  - ac-store
  - workspace-maker
  - consumer-install
---

# Leafcutter upstream bug report: defects that blocked a /plan-feature run in DIAGraph (2026-11-26)

## Context

These defects were found on 2026-11-26 while running `/plan-feature` in the DIAGraph
consumer repo (`roche-sandbox/dia-graph`). DIAGraph does not patch leafcutter locally,
so each item below gives only the DIAGraph-side workaround.

DIAGraph's submodule pin is `19c9dc778` (PR #1455, 2026-11-26), and that is also
`origin/main` of this repo as last fetched. Line numbers are given for the package
source (`templates/...`, `scripts/...`, `config/...`). Where the generated copy under
DIAGraph's `.leafcutter/` has different line numbers, both are given. Re-check against
main before fixing.

This report is the source of [EPIC-PlanFeatureRunBlockers](./Master_Plan.md) (2026-11-30),
which carries one buildable sub-ticket per item below (`01_` to `05_`). This file is not a
build ticket itself; set it to `done` when the five sub-tickets are done.

| # | Defect | Status | Severity |
|---|--------|--------|----------|
| 1 | A consumer's forked AC schema refuses the fields the it-po and test-designer agents write | CONFIRMED (source + reproduced) | high |
| 2 | `/plan-feature` cannot pause at a gate: pause-persist goes to `worktree-agent`, which refuses it | CONFIRMED (source + journal) | high |
| 3 | Workspace maker refuses `tree_clean` under `core.autocrlf=true` | CONFIRMED in source; mechanism reproduced on one file | medium |
| 4 | Workspace maker never fetches the package submodule when the main checkout's copy is not initialised | CONFIRMED in source; exact output from the run report | medium |
| 5 | Workspace removal cannot delete a top-level directory symlink (`.gemini`) | CONFIRMED in source | medium |

## 1. A consumer's forked AC schema refuses fields the agents write

Status: CONFIRMED by source reading and reproduced on 2026-11-30.

**What was run.** The `/plan-feature` IT PO and test-design stages wrote their fields
into DIAGraph AC records. `validate_ac_schema.py` and the `check-ac-schema` hook then
refused them.

**Exact output** (reproduction below, DIAGraph's schema):

```
AC schema validation FAILED:
  .../docs/acceptance-criteria/service-intelligence/SVC-9999a-1.yaml: schema violation at <root> — Additional properties are not allowed ('declared_files', 'test_intent' were unexpected)
```

**Expected.** Every field that a shipped agent template tells the agent to write is
accepted by the schema that the shipped validators apply in that install.

**Where it lives.**

- The agents write the fields:
  - `templates/agents/it-po.md:293` (§2.2b `declared_files`) and `:472`
    (§2.7 `test_intent`).
  - `templates/agents/test-designer.md:144` (`test_design_authorship`,
    `test_design_opened_files`) and `:344` (`file_findings`,
    `file_findings_opened_files`).
- The package schema `config/ac_store_schema.json` defines all of them: `hold_reason`
  at :316, `test_intent` at :525, `test_design_authorship` at :551,
  `test_design_opened_files` at :569, `file_findings` at :574,
  `file_findings_opened_files` at :605 and `declared_files` at :649. DIAGraph's
  `.leafcutter/config/ac_store_schema.json` is the same file apart from line endings
  (`diff --strip-trailing-cr` reports no difference).
- The validators read the **consumer repo's own** `config/ac_store_schema.json` first:
  - `scripts/ac_store/validate_ac_schema.py:85` (`_SCHEMA_REL`), `:116-119`
    (`_repo_schema`), and `:509`:
    `record_schema = schema and (_repo_schema(_infer_repo_root(path)) or schema)`.
    The package copy is only the fallback.
  - `templates/scripts/commit_guardian/_ac_schema_loader.py:22` and `:34`. The hook
    loads `<repo root>/config/ac_store_schema.json` only.

**Which copy is the source of truth, and how they drifted.** There are two, and that
is the defect. The package's `config/ac_store_schema.json` defines the field set. The
consumer's `config/ac_store_schema.json` is the copy that is actually enforced. The
build never writes or updates it, and nothing compares the two.

DIAGraph created its copy on 2026-08-18 (DIAGraph commit `0790d60d`, PR #215), adapted
from the shipped copy rather than copied verbatim, because the verbatim copy refused
972 of 972 DIAGraph records. The shipped copy:

- requires `components`;
- has an id pattern that refuses `N4J-*` ids;
- carries leafcutter's own component enum;
- has `additionalProperties: false` against a package-only field set.

The fork keeps `additionalProperties: false` at the root (DIAGraph
`config/ac_store_schema.json:35`). Upstream later added `declared_files`
(ACD-1600c-4), `test_intent` (ACD-2500b-1-i), `test_design_authorship` and
`test_design_opened_files` (ACD-2500c-3), `file_findings` and
`file_findings_opened_files` (ACD-2500d-1, -3-i) and `hold_reason` (ACD-2500d-2-i). None
of these reached the fork. Its last edit was 2026-11-25, a component-enum change only.
So the agent templates moved forward while the consumer's enforced schema stayed frozen.
A consumer cannot use the package schema instead, because it hard-codes the package's
own component enum.

**Repro** (fixtures left in `/tmp/claude-scratch/acfix-diag/` and `acfix-pkg/` on the
DIAGraph machine):

1. Make `<tmp>/config/ac_store_schema.json` a copy of DIAGraph's
   `config/ac_store_schema.json`.
2. Write a minimal AC under `<tmp>/docs/acceptance-criteria/service-intelligence/`
   with `declared_files: [{path: src/x.py, state: to_be_created}]` and one
   `test_intent` entry.
3. Run `python .leafcutter/scripts/ac_store/validate_ac_schema.py <that file>`. It
   refuses with the output above.
4. Control: repeat with the package schema in `<tmp>/config/`. It does **not** refuse
   `declared_files` or `test_intent`. It refuses only
   `components.0 'service-intelligence' is not one of [...]` and
   `parent None is not of type 'string'`, which are the consumer adaptations that
   forced the fork.

**Suggested fix.**

- Split the schema into a package-owned base, which owns the field set, and a consumer
  overlay, which owns the component enum, the id pattern, extra properties and nullable
  parents. Merge them at validate time in both `validate_ac_schema.py` and
  `_ac_schema_loader.py`.
- At minimum, warn in the build and in both validators when the repo-local schema lacks
  a top-level property that the package schema defines, and name the properties.
- Add a build check that every field an agent template instructs writing is a property
  of the schema the install enforces.

**DIAGraph workaround.** Add the seven properties to DIAGraph's
`config/ac_store_schema.json` by hand, copied from the package schema. This has not been
done yet, so the IT PO and test-designer output cannot be committed.

## 2. `/plan-feature` cannot pause at a gate

Status: CONFIRMED by source reading and the run journal.

**What was run.** `/plan-feature` as a background workflow run, `wf_55fccf2f-1ca`
(run id `psd-overview-projection-speed-20261126`). It reached the product-truth
mock-data gate `pt-gate-mockdata`, where nobody could answer it.

**Exact output.** The run returned
`{"status":"pause_persist_failed","gate_id":"pt-gate-mockdata",...}`. The journal
(`.../subagents/workflows/wf_55fccf2f-1ca/journal.jsonl`, lines 18-21) shows the
dispatch with `label: "pause-persist"` and the agent's reply:

```
I did not run the pause-store write. It is not one of this agent's two actions (`create` and `remove`), so it falls outside my role.
{"status": "not_run", "action": "pause_record_write", "gate_id": "pt-gate-mockdata",
 "run_id": "psd-overview-projection-speed-20261126",
 "reason": "Out of scope for workspace lifecycle agent; only create and remove are permitted.", ...}
```

The verification read `pause-persist-verify` then answered
`{"exists": false, "stale": false, "record": null}`.

**Expected.** At an unanswered gate the run writes its pause record and returns
`paused_awaiting_input` with the question, so that it can be resumed with
`resume_answer`.

**Where it lives** (`templates/workflows-js/plan-feature.js`):

- `:1758`: `pauseAtGate` sets `const _shellPermittedAgentId = "worktree-agent";`.
- `:1783`: `await agent(_persistPrompt, { agentType: _shellPermittedAgentId, label: "pause-persist" });`.
  The reply is discarded, so the refusal text never reaches the run's answer.
- `:1785-1800`: the verify read finds no record, so the run returns
  `pause_persist_failed`.
- The same agent receives the other pause-store verbs: `:1579` (every
  `readPauseRecordWithRetry` read) and `:1654`/`:1704` (`clear-pause-record`). On this
  run the reads happened to be carried out; the write was refused.
- `templates/agents/worktree-agent.md:71` (`.leafcutter/agents/worktree-agent.md:15`):
  "You have exactly two actions: **create** and **remove**." The agent is obeying its
  charter.
- `:1974-1985` (`buildPauseStoreCommand`) builds a compound shell line
  (`cd ... || exit 1; ...; if [ ! -f ... ]; then ...; fi; ...`). So simply switching
  `agentType` to `shell-runner`, which runs only one command, would be declined too.
  The comment at `:2199-2202` (generated copy `:2536-2539`) names the same constraint
  for the stage-end script steps, and refers to
  `tickets/00_inbox/TICKET-20261021-PlanFeatureScriptStepsToShellRunner.md`. That
  ticket was not found anywhere under this repo's `tickets/`.

Effect: in a background run, `/plan-feature` cannot pause for a human answer at any
gate. It fails at the first one, and there is no record to resume from.

**Suggested fix.**

- Make `buildPauseStoreCommand` emit one simple command with absolute paths, for
  example `python3 <abs>/.leafcutter/scripts/pause_store.py --store-dir <abs> write ...`,
  with no `cd` and no `if`, and send every pause-store verb to `shell-runner`.
  Alternatively, give one agent an explicit pause-store charter.
- Keep the persist reply and include it in the `pause_persist_failed` message.
- Add a test that every `agent()` dispatch in `plan-feature.js` names an agent whose
  charter permits that step. A dispatch is not proof that the step runs.

**DIAGraph workaround.** Drive the gates manually from the interactive session.

## 3. Workspace maker refuses `tree_clean` under `core.autocrlf=true`

Status: CONFIRMED in source. The git behaviour behind it was reproduced on one file.
The ~500-850-file count and the exact refusal are from the run report; the saved output
file is gone.

**What was run.** `python .leafcutter/scripts/worktree.py ensure --kind ac --slug <slug>`
in DIAGraph, where `core.autocrlf=true` is set in the user's `~/.gitconfig` (WSL).

**Exact output** (as reported): `VERIFY_FAILED: tree_clean`. After the install build,
`git status` listed about 500-850 tracked files as modified while `git diff` showed
nothing. Running the same command with
`GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.autocrlf GIT_CONFIG_VALUE_0=false` passed.

**Expected.** If the build leaves files whose content equals HEAD, the workspace is
clean.

**Where it lives** (`templates/scripts/worktree_readiness.py`):

- `:94-99` `tracked_changes` lists what the build changed with
  `git diff --name-only -z HEAD`. `:128-143` `restore_build_changes` restores only those
  paths.
- `:102-112` `tree_is_clean` decides the verdict with
  `git status --porcelain -z --untracked-files=no`.
- `:351-354` refuses `tree_clean` when that is not clean.

The two git reads disagree. DIAGraph's index holds LF blobs (`git ls-files --eol`:
`i/lf w/crlf`), so with `autocrlf=true` the checkout writes CRLF and the index records
the CRLF file size. The build then rewrites the generated files with the package's LF
bytes, so the content is identical after normalisation but the size differs. `git
status` treats a size change as modified without re-hashing. `git diff` compares the
content, finds no change and lists nothing. So these files are never restored, and
they are reported as dirty.

**Repro** (done 2026-11-30 in `/tmp/claude-scratch/crlf-repro`):

1. Add an LF file to the index with `autocrlf=false`.
2. Delete it and run `git -c core.autocrlf=true checkout -- a.txt`. The file now has
   CRLF.
3. Overwrite it with the same LF bytes.
4. `GIT_OPTIONAL_LOCKS=0 git -c core.autocrlf=true status --porcelain --untracked-files=no`
   prints `AM a.txt`.
5. `git -c core.autocrlf=true diff --name-only` prints nothing (only the
   "LF will be replaced by CRLF" warning).

**Suggested fix.**

- Use one definition of "changed" for both the restore list and the verdict.
- Or, on the `ensure` path only (not `verify`, which must not write), run
  `git update-index -q --refresh` after the build and before `tree_is_clean`.
- Or have the build leave a file alone when its normalised content already matches.

**DIAGraph workaround.** Run the maker with the `GIT_CONFIG_*` override above.

## 4. The package submodule is never fetched when the main checkout's copy is not initialised

Status: CONFIRMED in source. The exact refusal text is from the run report.

**What was run.** `worktree.py ensure` from a fresh DIAGraph clone, where the
`leafcutter/` submodule had not been initialised (`git submodule update --init` not
run).

**Exact output** (as reported): `BOOTSTRAP_FAILED: scripts/build.py is absent`, with the
answer reporting `layout: "dev"`.

**Expected.** The maker fetches the package submodule that the workspace's
`.gitmodules` declares, builds, and reports `layout: "consumer"` for an install that
keeps the package in a submodule.

**Where it lives.**

- `templates/scripts/worktree_install.py:87` (`init_package_submodule`):
  `if project_root is None or is_package(workspace / rel) or not (project_root / rel / _BUILD).is_file(): continue`.
  When the main checkout's own `leafcutter/` is empty, the fetch is skipped. The
  2026-11-24 entry in that file's DECISION HISTORY relaxed the gate from the full
  signature to `scripts/build.py`, but the gate still depends on the main checkout's
  copy.
- `:157-162`: with no package folder and no `workspace_install_command`, the maker
  raises `scripts/build.py is absent: ...`. `worktree_readiness.py:67-71` maps that to
  `BOOTSTRAP_FAILED`. If the command is declared, as DIAGraph's
  `scripts/rebuild_leafcutter.py` is, it fails later on the same missing
  `leafcutter/scripts/build.py`.
- `templates/scripts/worktree_layout.py:189-196` (`layout_for`) returns `consumer` only
  when the repo's parent directory is a different git repo. A submodule-layout adopter
  such as DIAGraph is therefore always reported as `dev`. The field is informational,
  but it points the reader at the wrong layout.

**Suggested fix.**

- Fetch whenever the workspace's `.gitmodules` declares the submodule and the workspace
  copy is not the package, whatever state the main checkout is in.
- Have `layout_for` report `consumer` when the package was found in a submodule or
  sub-folder (from `package_dir`).

**DIAGraph workaround.** Run `git submodule update --init leafcutter` in the main
checkout before asking for a workspace.

## 5. Workspace removal cannot delete a top-level directory symlink

Status: CONFIRMED in source. The exact refusal text is from the run report.

**What was run.** `worktree.py remove <workspace> --discard-token <token>` on a DIAGraph
workspace. Its root holds `.gemini -> .leafcutter/gemini`, a relative symlink to a
directory, created by the build.

**Exact output** (as reported): `PROCESS_HOLDS_FILES: ... could not delete .gemini`.
Deleting the symlink by hand and repeating the request finished the removal.

**Expected.** A link is removed as a link, as the docstring of
`delete_children_first` says ("A folder link is removed as a link").

**Where it lives** (`templates/scripts/worktree_remove_checks.py`):

- `:166-169`: a link is correctly kept away from `rmtree`, but then
  `func = os.rmdir if os.path.isdir(item) else os.unlink`. `os.path.isdir` follows the
  link, so a directory symlink gets `os.rmdir`, which fails on POSIX with
  `NotADirectoryError`.
- `:134-143` `rmtree_onerror` retries the same `os.rmdir`, which fails again, and the
  item is added to `failed`. `worktree_remove.py:250-251` and `:257-263` turn that into
  `PROCESS_HOLDS_FILES ... could not delete .gemini`. That code names a running program
  as the cause, which is wrong here.
- Side effect: before retrying, `rmtree_onerror` calls `os.chmod(target, ...)`, which
  follows the link. It changes the mode of the link's target (`.leafcutter/gemini`
  inside the workspace), using the link's own `lstat` mode (0o777).

**Suggested fix.** Remove links with `os.unlink` when `os.path.islink(item)` on POSIX.
On Windows, try `os.unlink` and then `os.rmdir`, because directory links need `rmdir`
there. In `rmtree_onerror`, skip the chmod for links, or use `follow_symlinks=False`.
Add a test with a top-level directory symlink in the workspace.

**DIAGraph workaround.** Delete `.gemini` by hand and make the same request again.

## Acceptance Criteria

- [ ] The maintainers have received this report (Hendrik / BrainCandy).
- [ ] Each item is either fixed upstream and picked up by the next DIAGraph pin bump, or
      closed with a reason.
- [ ] After the pin bump, the DIAGraph workarounds above are removed.

## Not verified

- Item 1: the refusal was reproduced on a fixture. The exact refusals from the
  2026-11-26 run itself were not re-read.
- Item 3: the saved maker output (`/tmp/claude-scratch/ensure-out.txt`) no longer
  exists. The refusal code and the file count come from the run report. The git
  mechanism was reproduced on one file, not with the full maker.
- Items 4 and 5: the maker was not re-run. The refusal texts come from the run report;
  the cause was confirmed by reading the code.
