---
title: "Reference: Sync With Main Step"
description: "Lookup for calling the shared catch-up step (sync_with_main.py): its inputs, the six statuses and what each leaves behind, every key of its one JSON answer, every reason code with its family and the caller action, the limits a caller can rely on, and the way out when a check fails on the shared line's own content."
type: reference
status: active
created: 2026-12-21
last_updated: 2026-12-21
components:
  - build_orchestration
  - git_vcs_operations
  - documentation_system
related_docs:
  - docs/reference/shared-commit-step.md
  - docs/architecture/components/build-orchestration.md
  - docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500d-1.yaml
  - docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500d-1-iv.yaml
---

# Sync With Main Step

Lets the author of a route, on any orchestration framework, look up how to call `sync_with_main.py`, what it accepts, and how to read and act on the one JSON answer it prints. Any caller that can start a process in the workspace and read its standard output can use it. The commit step has a sibling page: [Shared Commit Step](shared-commit-step.md).

The vocabulary on this page (statuses, answer keys, reason codes, families and caller actions) is read from `config/sync_step.json`. A test compares this page with that file, so the two cannot drift.

---

## Invocation

```bash
python <scripts>/sync_with_main.py [--workspace DIR]
```

| Property | Value |
|---|---|
| Working directory | The workspace (any directory inside the git work tree), unless `--workspace DIR` names it. |
| Standard output | Exactly one JSON object followed by a newline; nothing else is written there. |
| Exit code | `0` for `up_to_date` and `merged`; `1` for every other answer the step composes. If the step crashes before it can compose an answer, standard output is empty and the exit is non-zero. Branch on the JSON, never on the exit code alone. |
| Standard error | Diagnostics, progress and git's own output only; a caller parses standard output, not standard error. |
| Network | The step fetches from `origin` once per call, with a bounded wait; a wait that runs out is `step_fetch_failed`. |
| Interaction | The step never waits for input (no credential prompt, no editor, no pager). |

The step runs on the Python standard library alone. It is started as a plain command by a graph node (argument list, no shell), a test harness or a person at the command line; no input of it names or requires a workflow engine, an agent, the shell-runner relay, or an environment variable set by one of them.

---

## Inputs

| Input | Type | Required | Default | Description |
|---|---|---|---|---|
| `--workspace DIR` | directory | No | The current directory | A directory inside the git work tree to catch up. The answer's `workspace` key is that work tree's absolute root. A `DIR` (or current directory) that is not inside a work tree is refused (`policy_outside_workspace`), decided before any other git command. |
| `--help` | flag | No | n/a | Prints the usage text. |

There is no other option. Any other option is refused with `policy_unknown_option` before any git command runs, and the reason names the option. That covers `--rebase`, `--no-verify` and a request to allow unrelated histories. The remote name (`origin`) and the shared line (origin's default branch, read from origin) are not inputs.

Option names and defaults are checked against the built step's `--help` at review.

| Environment | Effect |
|---|---|
| A request to skip the workspace's commit checks (for example `SKIP`) | Ignored. The checks still run and the check ids asked for are named in `skip_request_ignored`. |

---

## Answer Keys

Every answer carries every key below, in every status. A key that does not apply holds the value in the "When it does not apply" column, never absent. The keys and their empty values are read from `config/sync_step.json`.

| Key | Type | When it does not apply | Meaning |
|---|---|---|---|
| `status` | string | always filled | One of `up_to_date`, `merged`, `conflict`, `deletions_found`, `hook_failed`, `refused`. |
| `reason_code` | string | `null` | Code from [Reason Codes](#reason-codes); `null` exactly when status is `up_to_date` or `merged`. |
| `reason` | string | `null` | Plain-words explanation; `null` exactly when status is `up_to_date` or `merged`. |
| `workspace` | string | `null` | Absolute root of the work tree; `null` only on `policy_outside_workspace`. |
| `shared_line` | string | `null` | `origin/<default branch>`, for example `origin/main`; `null` on a refusal made before the default branch is known. |
| `judged_against` | string (40 hex) | `null` | Id of the shared-line tip fetched in this call and judged against; `null` only on a refusal before or at the fetch. |
| `head_before` | string (40 hex) | `null` | Id of `HEAD` at the start of the call; `null` when the call refused before reading `HEAD`. |
| `merge_sha` | string (40 hex) | `null` | Id of the merge commit when status is `merged` and the call recorded one. |
| `merge_commits` | list of strings (40 hex) | `[]` | Ids of every merge commit this call recorded, oldest first; two when a call finishes a conflict's merge and then merges a newer tip. |
| `merge_in_progress` | boolean | `false` | `true` when the call ends with a merge in progress that the step itself started or continued: after `conflict`, after `hook_failed`, after `deletions_found` on a call that started or continued a merge, after a continuation refused for changes outside the merge, and after a refusal raised once the step's own merge had started (`step_audit_unreadable`, `step_audit_inspected_nothing`, `step_index_locked`, or `step_vcs_error` at the merge commit). `false` otherwise, including `deletions_found` on the `up_to_date` path and a merge in progress that the step did not start. |
| `conflicted_files` | list of strings | `[]` | Repo-relative POSIX paths sorted by path; non-empty exactly when status is `conflict`. |
| `base_branch` | string | `null` | Equal to `shared_line` exactly when status is `conflict`: the conflict resolver's input name. |
| `head_branch` | string | `null` | Short name of the current branch exactly when status is `conflict`: the conflict resolver's input name. |
| `deleted_shared_content` | list of objects | `[]` | One `{path, deleted_lines, whole_file}` per file that lost shared-line content, sorted by path; non-empty exactly when status is `deletions_found`. `deleted_lines` is an integer of at least 1 or the string `"binary"`; `whole_file` is a boolean. |
| `own_deletions` | list of objects | `[]` | The same shape, for lines the branch's own commits deleted deliberately. Filled on every audited outcome; listed, never stopped. |
| `audit` | object | `null` | `null` when no audit ran, else `{compared_against, files_differing, result_tree, shared_tree}`: two 40-hex commit/tree ids around an integer `files_differing` of 0 or more. `compared_against` equals `judged_against`. |
| `hook_name` | string | `null` | The failing check; filled when status is `hook_failed`. |
| `failing_files` | list of strings | `[]` | Paths named by the failing check; filled when status is `hook_failed`. |
| `hook_output` | string | `null` | The failing check's output, verbatim; filled when status is `hook_failed`. |
| `skip_request_ignored` | list of strings | `[]` | Check ids the caller asked to skip and the step ignored. |
| `check_sources_changed` | list of strings | `[]` | Repo-relative paths, sorted, that the merge brings in from the shared line under a configured check-source location, so a caller knows the deployed checks are now stale. Filled on `merged` and, describing the merge in progress, on `conflict`, `deletions_found` and `hook_failed`; `[]` on `up_to_date` and `refused`. The step rebuilds nothing. |
| `answer_version` | integer | always filled | Contract version; `1` at present. |

---

## Statuses

| Status | Anchor |
|---|---|
| `up_to_date` | [up_to_date](#up_to_date) |
| `merged` | [merged](#merged) |
| `conflict` | [conflict](#conflict) |
| `deletions_found` | [deletions_found](#deletions_found) |
| `hook_failed` | [hook_failed](#hook_failed) |
| `refused` | [refused](#refused) |

### up_to_date

The shared-line tip fetched in this call is already contained in the branch.

- Branch: no commit made, `HEAD` unchanged. Working tree: unchanged.
- Merge in progress: no; none was started.
- The result is still compared with the shared line, so content lost in an earlier merge is caught: such a call answers `deletions_found` instead, not `up_to_date`.
- Exit `0`. `reason_code` and `reason` are `null`.

### merged

The branch gained one two-parent merge commit: first parent the branch tip (`head_before`), second parent the fetched tip (`judged_against`), recorded with the workspace's commit checks running.

- Branch: one new merge commit, even when a fast-forward would have been possible; every earlier commit keeps its id. Its message names the shared line and the full id of the merged tip. Two merge commits when the call finishes a conflict's merge and then merges a newer tip.
- Working tree: holds the merge result.
- Merge in progress: no.
- Exit `0`. `reason_code` and `reason` are `null`.

Merged does not mean every merged file was checked. During a merge, pre-commit hands an ordinary check only the conflicted files, so on a clean merge only checks configured to run regardless of file names (`always_run`) look at the result. See the known issue [KI-CG-20261012](../known-issues/commit-guardian/open-high-ki-cg-20261012-merge-precommit-checks-conflicts-only-and-file-size-times-out.md).

### conflict

Git's merge of the fetched tip stopped on conflicts, or a second call found the resolution unfinished.

- Branch: no merge commit; `HEAD` unchanged.
- Working tree and index: git's own merge result, left as git wrote it. The step changes no conflicted file's content and does not abort.
- Merge in progress: yes (`merge_in_progress` `true`), left for the conflict resolver or a person.
- `conflicted_files` lists the paths. `base_branch` and `head_branch` are the conflict resolver's input names. `reason_code` is `conflict_unmerged_paths` or `conflict_markers_remain`.
- A second call treats that merge as its own continuation: it fetches again, audits and records the merge, or answers again.

### deletions_found

The audit found that the result would lose content of the shared line.

- Branch: no merge commit; `HEAD` unchanged.
- Working tree: unchanged by the step; the merge the call started or continued is left as it was.
- Merge in progress: yes when the call started or continued a merge; no on the `up_to_date` path, where none is started.
- `deleted_shared_content` names every file and its deleted-line count. The branch's own deliberate deletions are listed in `own_deletions`, not stopped.
- Exit `1`.

### hook_failed

The workspace's commit checks refused the merge commit.

- Branch: no merge commit; `HEAD` unchanged.
- Working tree: every change from the shared line is present; the step edits no file.
- Merge in progress: yes, ready for a second call once the cause is fixed.
- `hook_name`, `failing_files` and `hook_output` carry the check's complaint. A request to skip the checks is ignored and named in `skip_request_ignored`.

### refused

The step declined or could not finish. Nothing was recorded on the branch.

- Branch and working tree: as before the call, except that a refusal made after the fetch has updated the workspace's own remote-tracking ref for the shared line, and that a merge the step started or continued stays in progress (the step never aborts one).
- Origin: no ref changes, ever.
- Merge in progress: `false`, except when the step's own merge is left in progress (`true`): a continuation refused for changes outside the merge, or a refusal raised after the step started its merge (an unreadable or empty audit, a locked index, a git error at the merge commit). A merge the step did not start stays exactly as found.
- `reason_code` is a `policy_` or `step_` code.

---

## Reason Codes

The enumeration is read from `config/sync_step.json`. Each code belongs to the family of the status it may accompany; a code outside its status's family is a contract violation. `up_to_date` and `merged` carry no code.

Caller actions: **stop** means the caller does not call again unchanged and reports; **hand off** means the caller passes the answer to the party named. No code's action is **retry**: no family has it and the answer reader never decides a retry, because an automatic retry of a fetch, lock or audit failure would repeat it unseen. For `step_` codes a person calls again once the cause is gone.

### policy_ (status `refused`)

Caller action: stop. Do not retry; fix the request or the workspace.

| Code | Raised when |
|---|---|
| <a id="policy_protected_branch"></a>`policy_protected_branch` | The current branch is the protected `main`, `master` or origin's default branch. |
| <a id="policy_detached_head"></a>`policy_detached_head` | The workspace is on no branch. |
| <a id="policy_dirty_tree"></a>`policy_dirty_tree` | A tracked file has changes outside the merge (on a continuation, an unstaged change to a path the merge did not touch). |
| <a id="policy_untracked_in_the_way"></a>`policy_untracked_in_the_way` | Untracked files stand in the way of the merge. |
| <a id="policy_foreign_operation_in_progress"></a>`policy_foreign_operation_in_progress` | A merge the step did not start, or a rebase, cherry-pick, revert or patch application, is in progress. |
| <a id="policy_unrelated_history"></a>`policy_unrelated_history` | The branch and the fetched shared-line tip share no commit. |
| <a id="policy_outside_workspace"></a>`policy_outside_workspace` | `--workspace` (or the current directory) is not inside a git work tree. |
| <a id="policy_checks_not_installed"></a>`policy_checks_not_installed` | The workspace's commit checks are not installed. There is no opt-out; ask the workspace maker for the workspace again. |
| <a id="policy_unknown_option"></a>`policy_unknown_option` | An option the step does not accept, for example `--rebase`; the reason names it. |
| <a id="policy_no_origin_remote"></a>`policy_no_origin_remote` | The workspace has no remote named `origin`. |

### step_ (status `refused`)

Caller action: stop. The step could not finish; neither the step nor the reader retries, and a person calls again once the cause is gone.

| Code | Raised when |
|---|---|
| <a id="step_fetch_failed"></a>`step_fetch_failed` | The fetch from origin failed or ran out of its bounded wait; the reason quotes the error. |
| <a id="step_default_branch_unreadable"></a>`step_default_branch_unreadable` | Origin did not report its default branch. There is no fallback to `main`. |
| <a id="step_shared_line_missing"></a>`step_shared_line_missing` | Origin has no branch named by its default branch. |
| <a id="step_audit_unreadable"></a>`step_audit_unreadable` | The comparison of the merged result with the fetched tip could not be read. No merge commit is recorded. |
| <a id="step_audit_inspected_nothing"></a>`step_audit_inspected_nothing` | The comparison reported zero differing files while the two tree ids differ; a zero count is clean only when the ids are equal. |
| <a id="step_vcs_error"></a>`step_vcs_error` | A git operation failed, git could not run, the committer identity is missing, or the step hit an unexpected error. |
| <a id="step_index_locked"></a>`step_index_locked` | Another process holds the index lock and the merge commit could not be recorded for a reason that is not a check. |
| <a id="step_committed_tree_lost_shared_content"></a>`step_committed_tree_lost_shared_content` | A workspace commit check changed the index, and the tree of the recorded merge commit lacks content of the fetched shared line although the audited index did not. The commit is kept and listed in `merge_commits`; the step never resets or amends it, and the answer is never `merged`. |
| <a id="step_config_unreadable"></a>`step_config_unreadable` | `config/sync_step.json` is missing or does not match its schema. The reason names the file; no fetch or merge happens. There is no fallback vocabulary. |

### conflict_ (status `conflict`)

| Code | Caller action | Raised when |
|---|---|---|
| <a id="conflict_unmerged_paths"></a>`conflict_unmerged_paths` | hand off to the conflict resolver | Paths are on git's unmerged list. |
| <a id="conflict_markers_remain"></a>`conflict_markers_remain` | stop (a person removes the markers, stages the file and calls again) | A file staged as resolved still holds conflict markers. Git's unmerged list is then empty, so a resolver would find nothing to do. When both kinds are present this is the code. |

### deletions_ (status `deletions_found`)

| Code | Caller action | Raised when |
|---|---|---|
| <a id="deletions_of_shared_content"></a>`deletions_of_shared_content` | stop | The result is missing lines or files of the shared line as just fetched. |

### check_ (status `hook_failed`)

| Code | Caller action | Raised when |
|---|---|---|
| <a id="check_failed"></a>`check_failed` | hand off the check failure | A commit check refused the merge commit. Reported at once with the check's output verbatim; never retried. |

---

## Limits a Caller Can Rely On

The step never pushes, never rebases, never squashes, never resolves a conflict and never stashes.

| Limit | Guarantee |
|---|---|
| Never pushes | No ref in origin changes on any outcome. The only ref written besides the branch is the workspace's own remote-tracking ref for the shared line, updated by the fetch. |
| Never rebases, squashes or fast-forwards | The only commit it records is a two-parent merge commit; no earlier commit on the branch changes id. |
| Never resolves a conflict | It changes no conflicted file's content beyond what git's merge wrote. |
| Never stashes | The only commands that change state are fetch, merge without committing, and commit. It never restores paths, resets the index or `HEAD`, cleans, checks out paths or aborts a merge. |
| Checks always run | The merge commit is recorded with the workspace's commit checks running. No option or environment value switches them off. |
| Audit before commit | The result is compared with the fetched tip before any merge commit, so a merge that loses shared-line content is never recorded. |
| Always judged fresh | `judged_against` is the tip fetched in this call, never the pre-fetch ref. |

---

## When a Check Fails on the Shared Line's Own Content

When `hook_failed` is caused by content that came from the shared line, fixing that content inside the merge does not work. Changing a line of the shared line's content inside the merge is a removal made inside a merge, which the audit never counts as the branch's own, so the next call ends in `deletions_found`; a request to skip the check is ignored, and the step never retries.

The way out:

1. Abort the merge yourself (the step never aborts).
2. Land the fix on the shared line first.
3. Run the catch-up again.

A fix that touches only paths the shared line does not have (branch-own or new paths) goes through on the second call.

---

## See Also

- [Shared Commit Step](shared-commit-step.md) -- the sibling step for committing named files.
- [Build Orchestration](../architecture/components/build-orchestration.md) -- the component that owns the shared steps.
- `config/sync_step.json` -- the vocabulary: statuses, answer keys, reason codes, caller actions and check-source locations.
- `templates/scripts/sync_with_main.py` -- the step.
- Known issue [KI-CG-20261012](../known-issues/commit-guardian/open-high-ki-cg-20261012-merge-precommit-checks-conflicts-only-and-file-size-times-out.md) -- merge-time checks see only conflicted files.
