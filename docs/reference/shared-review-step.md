---
title: "Reference: Shared Review Step"
description: "Lookup for calling the shared review step (open_pr.py): its inputs, every key of its one JSON answer, the four statuses and what a caller does next, the reason codes by family, the rules a caller can rely on, what the step never does, and one captured answer per status."
type: reference
status: active
created: 2026-12-23
last_updated: 2026-12-23
components:
  - build_orchestration
  - git_vcs_operations
  - documentation_system
related_docs:
  - docs/architecture/agent_delivery_workflows.md
  - docs/reference/shared-commit-step.md
  - docs/reference/skills-config-fields.md
  - docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500c-1-iv.yaml
---

# Shared Review Step

Lets the author of a route, or of a graph node on any orchestration framework, look up how to call `open_pr.py`, what it accepts, and how to read and act on the one JSON answer it prints. Any caller that can start a process in the workspace and read its standard output can use it.

---

## Invocation

```bash
python <install>/scripts/open_pr.py --workspace DIR (--title TEXT | --title-file FILE) --body-file FILE [--base BRANCH] [--expect-head SHA]
```

| Property | Value |
|---|---|
| Deployed path | `<install>/scripts/open_pr.py` (source: `templates/scripts/open_pr.py`). |
| Standard output | Exactly one JSON object followed by a newline; nothing else is written there. The one exception is a crash so early that no answer could be composed: standard output is then empty, the exit status is `1` and standard error says why. |
| Exit status | `0` for `opened` and `reused`; `1` for `refused` and `failed`. The one answer is printed in every case, including the bootstrap answer. |
| Standard error | Diagnostics only; a caller parses standard output. |
| Input from a person | None is requested; the step never prompts. Every git, gh and ssh call it starts has standard input closed, `GIT_TERMINAL_PROMPT=0` and `GH_PROMPT_DISABLED=1`; a call that still asks for input ends `failed` / `step_awaited_input`. |
| Time | One deadline, `step_time_limit_seconds`, runs from the start of the call and covers every command and the pauses between look-ups. A caller needs no timeout of its own below it. |

---

## Inputs

| Input | Type | Required | Description |
|---|---|---|---|
| `--workspace DIR` | directory | Yes | The git work tree whose current branch is delivered. A missing option, a path that is not a directory, or one that is not a git work tree, is refused (`policy_workspace_invalid`). |
| `--title TEXT` | string | One of `--title` / `--title-file` | The review's title, written by the caller. |
| `--title-file FILE` | file path | One of `--title` / `--title-file` | File holding the review's title. A caller that goes through a shell uses `--title-file` and quotes every path, so the title text never passes through shell quoting. Giving neither or both, an unreadable file or an empty title is refused (`policy_title_missing`). |
| `--body-file FILE` | file path | Yes | File holding the review's description, written by the caller. Its text becomes the description unchanged. Missing option, missing file, unreadable file and empty file are each refused (`policy_body_file_missing`, `policy_body_file_not_found`, `policy_body_file_unreadable`, `policy_body_file_empty`). |
| `--expect-head SHA` | full commit id | No | The only commit the step may send. It is pushed as that commit, and the step is refused (`policy_head_moved`) when the workspace head is another one. |
| `--base BRANCH` | branch name | No | The branch the review targets. Without it the base is the repository's default branch. |

No other option exists and abbreviations are off. An unknown or malformed option is not a usage error: it is answered `refused` with `policy_unknown_option`.

---

## Answer Keys

Every answer carries every key below, at `null` unless the status fills it. The keys are read from `config/open_pr_step.json` (`answer_keys`).

| Key | Type | Empty value | Meaning |
|---|---|---|---|
| `status` | string | `null` | One of `opened`, `reused`, `refused`, `failed`. |
| `reason_code` | string | `null` | Machine-readable code from the vocabulary below; `null` on `opened` and `reused`. |
| `reason` | string | `null` | Human-readable explanation of the code. |
| `pr_number` | integer | `null` | Number of the review that was opened or reused. |
| `pr_url` | string | `null` | Address of that review. |
| `path_used` | string | `null` | `cli` or `rest`: which way the review was created. `null` on `reused`. |
| `head` | string | `null` | The workspace's current branch, when it could be read. |
| `base` | string | `null` | The base branch, once settled. On `reused` it is the base of the existing review, which can differ from `--base`. |
| `account` | string | `null` | The GitHub account gh reported as active, once read. |
| `detail` | string | `null` | The failing command and its error output, verbatim, when a command failed. |
| `answer_version` | integer | `null` | Contract version; `1` at present. `null` marks the bootstrap answer. |

### Bootstrap answer

When `config/open_pr_step.json` itself cannot be read, the step has no vocabulary to answer from. It prints one answer with `status` `failed` and `reason_code` `step_config_unreadable`, carrying the same eleven keys. `answer_version` is `null` in that answer and in no other; a caller that reads `answer_version` as `null` has received the bootstrap answer and must treat it as `failed`.

---

## Statuses

| Status | Meaning | Filled keys | Caller does next |
|---|---|---|---|
| `opened` | The step created one review and then found it. | `status`, `pr_number`, `pr_url`, `path_used`, `head`, `base`, `account`, `answer_version`. `reason_code`, `reason`, `detail` stay `null`. | Continue. Record `pr_number` and `pr_url`. |
| `reused` | An open review for the branch already existed; none was created. | `status`, `pr_number`, `pr_url`, `head`, `base`, `account`, `answer_version`. `path_used`, `reason_code`, `reason`, `detail` stay `null`. | Continue, exactly as for `opened`. The existing review's title and description are unchanged. |
| `refused` | The request cannot be honoured; nothing was opened. | `status`, `reason_code` (a `policy_` code), `reason`, `answer_version`; `head`, `base`, `account` as far as they were known; `detail` when a command's output explains it. | Stop and fix the request, then call again with the corrected input. A repeat of the unchanged call is answered the same way. |
| `failed` | The step could not finish; the request itself was acceptable. | `status`, `reason_code` (a `step_` code), `reason`, `answer_version`; `head`, `base`, `account` as far as they were known; `detail` when a command failed. | Decide whether to call again, per the `step_` table below. A repeat never creates a second review. |

The step refuses to emit a code outside its status's family: `refused` carries only `policy` codes and `failed` only `step` codes (`status_families` in the contract file).

---

## Reason Codes

The enumeration is read from `config/open_pr_step.json` (`reason_codes`).

### policy (status `refused`)

Caller rule: stop; fix the request; do not repeat the unchanged call.

| Code | Raised when |
|---|---|
| `policy_protected_branch` | The workspace's branch is `main`, `master`, the default branch the remote reports, or the default branch the hosting service reports. |
| `policy_detached_head` | The workspace is on no branch. |
| `policy_head_moved` | The workspace head is not the commit named by `--expect-head`. Nothing is sent. |
| `policy_no_remote` | The workspace has no remote named `origin`. |
| `policy_base_is_head` | The review's base is the branch itself. |
| `policy_nothing_to_deliver` | The branch holds nothing its base lacks, and no open review exists to reuse. Known gap: the branch has already been pushed when this is answered. |
| `policy_title_missing` | Neither or both of `--title` and `--title-file` were given, or the title file cannot be read or holds no title. |
| `policy_body_file_missing` | `--body-file` was not given. |
| `policy_body_file_not_found` | The body file does not exist. |
| `policy_body_file_unreadable` | The body file cannot be read. |
| `policy_body_file_empty` | The body file is empty. |
| `policy_account_mismatch` | The install configuration names an account and gh still reports another as active after the switch. |
| `policy_account_not_logged_in` | The install configuration names an account that gh has not logged in. |
| `policy_account_config_invalid` | `github_delivery` in the install configuration is not an object, or its `account` or `repository` is not a non-empty string (`repository` also `owner/name`). |
| `policy_unknown_option` | An option the step does not accept, or a malformed one. |
| `policy_workspace_invalid` | `--workspace` is not a directory, or is not a git work tree. |

### step (status `failed`)

Caller rule: the step could not finish. A repeat call is always safe: an open review is reused, never duplicated. Whether a repeat can succeed depends on the cause, shown in the last column.

| Code | Raised when | Call again |
|---|---|---|
| `step_config_unreadable` | `config/open_pr_step.json` is missing or invalid, or an install configuration that exists cannot be read or does not hold a JSON object. An install configuration that does not exist is not an error: no account is named. | Only after the file is repaired. |
| `step_gh_unavailable` | The gh command cannot be run. | Only after gh is installed and on `PATH`. |
| `step_git_unavailable` | The git command cannot be run (also answered when ssh, asked for the host behind an `origin` alias, cannot be run). | Only after git is installed and on `PATH`. |
| `step_gh_output_unreadable` | The gh call that reads the repository's default branch exited `0` but printed something that is not one JSON document of the shape `{"defaultBranchRef": {"name": ...}}`. | Yes; stop and report when it repeats. |
| `step_auth_status_unreadable` | gh's report of the active account, or of the host behind the origin alias, cannot be read. | Yes; stop and report when it repeats. |
| `step_default_branch_unreadable` | The remote's default branch cannot be read (`git ls-remote`), or the gh call for the hosting service's default branch exited non-zero. | Yes; stop and report when it repeats. |
| `step_push_rejected` | The remote rejected the push of the branch. | Only after the cause named in `detail` is removed. |
| `step_push_failed` | The push failed for a reason other than rejection. | Yes; stop and report when it repeats. |
| `step_probe_failed` | Looking for an existing review failed or printed something other than the list asked for, or the base cannot be fetched or compared with the branch. A failed look-up is never read as "no review". | Yes; stop and report when it repeats. |
| `step_probe_ambiguous` | Several open reviews exist for the branch and none, or more than one, has the step's base, so none is chosen. | Only after a person resolves the duplicates. |
| `step_create_failed` | Creating the review failed and the failure was not the EMU `createPullRequest` error. Before this is answered the step looks once more and reuses a review opened meanwhile. | Yes; stop and report when it repeats. |
| `step_rest_fallback_failed` | The REST creation, tried after the EMU error, failed. The same last look applies. | Yes; stop and report when it repeats. |
| `step_repo_unresolved` | `owner/name` cannot be read from `origin` (a drive path such as `C:/...` counts as unreadable). `github_delivery.repository` does not replace this: `origin` must still be readable. | Only after `origin` is corrected. |
| `step_unconfirmed` | The pushed branch is not on the remote at the workspace's head commit, or a review was reported but could not be seen afterwards, within `confirmation_attempts`. The review may exist. | Yes; the repeat reuses it if it exists. |
| `step_awaited_input` | A git, gh or ssh call failed and its output, compared without regard to case, holds one of the `awaited_input_markers` (listed below): it asked for input and no person can answer. A failure whose output holds no marker keeps its own code. | Only after credentials or configuration no longer need input. |
| `step_timed_out` | The call's one deadline, `step_time_limit_seconds`, passed, or a command was still running at it; that command is killed with everything it started. | Yes; stop and report when it repeats. |
| `step_internal_error` | An unexpected error; answered, never a traceback. | Stop and report. |

### Contract values

| Contract key | Value | Meaning |
|---|---|---|
| `answer_version` | `1` | Version of the answer contract. |
| `statuses` | `opened`, `reused`, `refused`, `failed` | The only values of `status`; `status_families` gives each its reason-code family (`refused` is `policy`, `failed` is `step`, the other two have none). |
| `cleared_environment_variables` | `GH_TOKEN`, `GITHUB_TOKEN` | Removed from the environment of every child the step starts, so of every gh call. |
| `always_protected_branches` | `main`, `master` | Refused as the delivered branch, besides the default branches the remote and the hosting service report. |
| `awaited_input_markers` | `could not prompt`, `terminal prompts disabled`, `could not read Username`, `could not read Password`, `when not running interactively`, `To get started with GitHub CLI` | Text that, in the output of a failed git, gh or ssh call (case ignored), ends the call `step_awaited_input`. |
| `emu_block_marker` | `createPullRequest` | Text in the creation error that marks the EMU block. |
| `emu_denial_marker` | `Enterprise Managed User` | Text that, together with the marker above, identifies the EMU denial. |
| `confirmation_attempts` | `3` | Looks the step makes for the review before it answers `step_unconfirmed`. |
| `confirmation_interval_seconds` | `2` | Seconds between those looks. |
| `step_time_limit_seconds` | `300` | Wall-clock limit of the step. |

Adding a code or an answer key is a config edit and is additive. Renaming or removing a code, or moving a code to another family, is breaking and needs `answer_version` to change. The shape of the file is `config/open_pr_step.schema.json`.

---

## Rules a Caller Can Rely On

| Rule | Guarantee |
|---|---|
| Account | The account comes from the install configuration key `github_delivery.account` (see [skills-config-fields.md](skills-config-fields.md#build-behavior)), or no switch is made. After a switch the step reads gh's own report and refuses on a mismatch. The step holds no account name. |
| Environment tokens | `GH_TOKEN` and `GITHUB_TOKEN` are cleared for every gh call (and for every git and ssh call too). |
| Description | The description is the caller's body file, unchanged. The title is the caller's text. |
| One review | An open review for the branch is reused and never duplicated; its title and description are left as they were. |
| Protected branches | `main`, `master` and the repository's default branch are refused as the delivered branch (`policy_protected_branch`), before anything is pushed. |
| Before anything is sent | Every refusal and failure up to and including `policy_protected_branch` and `policy_base_is_head` leaves the remote and the reviews untouched. From the push on they do not: a branch refused as `policy_nothing_to_deliver` is already on the remote. |
| Base | With no `--base`, the base is the repository's default branch, never an assumed `main`. |
| Push | The workspace's own branch is pushed with its upstream set, without force. |
| REST path | The REST path is used only when the CLI creation fails with the EMU `createPullRequest` error; `path_used` then reads `rest`. |
| Seen before said | `opened` or `reused` is answered only once the review can be seen in the repository's reviews. |
| Refusals are answers | Every refusal and every failure, including an unexpected one, is one JSON answer with exit `1`. |

---

## What the Step Never Does

| Never | Meaning |
|---|---|
| Merge | It never merges, sets auto-merge on, closes, reopens, or marks a review ready or draft. Merging stays with finalize. |
| Write text | It never writes a title or a description; both come from the caller. |
| Ask a person | It never prompts. Input that gh or git asks for is answered `failed` / `step_awaited_input`; a caller does not need to supply a terminal or credentials prompt handler. |

---

## Example Answers

Each answer below was captured from the built step, run as a subprocess with standard input closed, in a workspace on the branch `feature/bo-9999-demo`, with title `feat: demo`, a body file and no `--base`. The values were not altered; only line breaks were added. The account `octo-emu-corp` and the addresses `https://github.com/octo/demo/pull/NN` are test-fixture values, not a real account or repository.

### opened

Call: a review-creating fake gh; exit `0`.

```json
{
  "status": "opened",
  "reason_code": null,
  "reason": null,
  "pr_number": 100,
  "pr_url": "https://github.com/octo/demo/pull/100",
  "path_used": "cli",
  "head": "feature/bo-9999-demo",
  "base": "main",
  "account": "octo-emu-corp",
  "detail": null,
  "answer_version": 1
}
```

### reused

Call: an open review 42 exists for the branch; exit `0`.

```json
{
  "status": "reused",
  "reason_code": null,
  "reason": null,
  "pr_number": 42,
  "pr_url": "https://github.com/octo/demo/pull/42",
  "path_used": null,
  "head": "feature/bo-9999-demo",
  "base": "main",
  "account": "octo-emu-corp",
  "detail": null,
  "answer_version": 1
}
```

### refused

Call: the workspace is on `main`; exit `1`.

```json
{
  "status": "refused",
  "reason_code": "policy_protected_branch",
  "reason": "main is a protected branch",
  "pr_number": null,
  "pr_url": null,
  "path_used": null,
  "head": "main",
  "base": "main",
  "account": "octo-emu-corp",
  "detail": null,
  "answer_version": 1
}
```

### failed

Call: `PATH` holds git and ssh and no gh; exit `1`.

```json
{
  "status": "failed",
  "reason_code": "step_gh_unavailable",
  "reason": "cannot run gh: [Errno 2] No such file or directory: 'gh'",
  "pr_number": null,
  "pr_url": null,
  "path_used": null,
  "head": "feature/bo-9999-demo",
  "base": null,
  "account": null,
  "detail": null,
  "answer_version": 1
}
```

---

## See Also

- [Agent Delivery Workflows](../architecture/agent_delivery_workflows.md) — where routes reach the review phase.
- [Shared Commit Step](shared-commit-step.md) — the sibling step that records the commit before it is delivered, with the same one-answer shape.
- [Skills Config Fields](skills-config-fields.md) — the install configuration, including `github_delivery`.
- `config/open_pr_step.json` — the vocabulary: answer keys, reason codes, protected branches and limits.
- `config/open_pr_step.schema.json` — the shape of that file.
- `templates/scripts/open_pr.py` — the step.
