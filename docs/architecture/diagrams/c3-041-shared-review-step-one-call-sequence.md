---
title: "Shared Review Step — One Call Sequence"
description: "L3 sequence diagram of one call of the shared review step templates/scripts/open_pr.py, from the caller to its one JSON answer: contract, inputs and install configuration checked, the target repository resolved, the account settled with token variables cleared and prompting off, the default branch read and a protected head refused, the branch sent, the look-up for an open review, creation through the gh command line with the REST attempt on the EMU error only, the confirming read-back and the one answer. Every refused exit carries the policy_ family and every failed exit the step_ family of config/open_pr_step.json. The step merges nothing, asks no person anything and writes no text."
type: architecture
flight_level: L3-Component
diagram_type: sequence
status: draft
root: true
created: 2026-12-22
last_updated: 2026-12-23
source_ticket: null
components:
  - build_orchestration
  - git_vcs_operations
  - documentation_system
related_docs:
  - docs/architecture/components/build-orchestration.md
  - docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500c-4.yaml
  - docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500c-4-vii.yaml
related_code:
  - templates/scripts/open_pr.py
  - templates/scripts/open_pr_config.py
  - config/open_pr_step.json
  - config/open_pr_step.schema.json
tags:
  - shared-review-step
  - open-pr
  - find-or-open
  - BO-4500c-4-vii
---

# Shared Review Step — One Call Sequence

One call of `templates/scripts/open_pr.py`, from the caller to its one JSON answer. The caller
is a graph node or a route. It hands over a title and a body file it wrote itself. The step
checks, settles the account, sends the branch, finds or opens one review, confirms it can be
seen, and prints one answer. The steps are numbered as in the ORDER OF ONE CALL block of
BO-4500c-4's notes.

```mermaid
sequenceDiagram
    autonumber
    participant C as Caller (a graph node or a route)
    participant S as Review step (open_pr.py)
    participant G as gh
    participant R as Remote (origin and the hosting service)

    C->>S: open_pr.py --workspace W, --title T or --title-file F, --body-file B, optional --base X
    Note over S: 1. contract, inputs, install configuration. Steps 1 to 4 change nothing outside the workspace
    Note over S,G: every git, gh and ssh call of the step has standard input closed, GH_TOKEN and GITHUB_TOKEN removed, GIT_TERMINAL_PROMPT=0 and GH_PROMPT_DISABLED=1, and shares one deadline for the whole call
    S->>S: read config/open_pr_step.json
    S--xC: EXIT failed [step_] step_config_unreadable - the contract file cannot be used (bootstrap answer)
    S->>S: parse the options, check the workspace folder, the title and the body file (read, never written)
    S--xC: EXIT refused [policy_] policy_unknown_option, policy_workspace_invalid, policy_title_missing
    S--xC: EXIT refused [policy_] policy_body_file_missing, policy_body_file_not_found, policy_body_file_unreadable, policy_body_file_empty
    S->>S: git rev-parse - the workspace is a git work tree
    S--xC: EXIT failed [step_] step_git_unavailable - git cannot be run, here or at any later git call
    S--xC: EXIT refused [policy_] policy_workspace_invalid - not a git work tree
    S->>S: read the install configuration - github_delivery account and repository
    S--xC: EXIT failed [step_] step_config_unreadable - the install configuration cannot be read
    S--xC: EXIT refused [policy_] policy_account_config_invalid - github_delivery is malformed
    S->>S: read the head branch
    S--xC: EXIT refused [policy_] policy_detached_head - the workspace is on no branch
    Note over S,R: 2. resolve the target repository
    S->>S: host from origin (ssh -G for an alias), repository the configured one, else owner and name from origin
    S--xC: EXIT refused [policy_] policy_no_remote - no remote named origin
    S--xC: EXIT failed [step_] step_repo_unresolved, step_auth_status_unreadable - owner and name unreadable from origin even when a repository is configured, or the ssh host unreadable

    Note over S,G: 3. settle the account - gh presence is shown by the first gh call, there is no separate probe
    S->>G: gh auth switch --hostname H --user A (only when the configuration names an account)
    S--xC: EXIT failed [step_] step_gh_unavailable - gh cannot be run, here or at any later gh call
    S--xC: EXIT refused [policy_] policy_account_not_logged_in - gh holds no login for A
    S->>G: gh auth status --hostname H - read the active account for H
    S--xC: EXIT failed [step_] step_auth_status_unreadable - no active account readable for H
    S--xC: EXIT refused [policy_] policy_account_mismatch - the active account is not A

    Note over S,R: 4. read the default branch, refuse a protected head
    S->>R: git ls-remote --symref origin HEAD - the default branch the remote reports now
    S->>G: gh repo view --json defaultBranchRef
    G-->>S: the hosting service's default branch, which only widens the protected set
    S--xC: EXIT failed [step_] step_default_branch_unreadable, step_gh_output_unreadable - a call failed (default_branch_unreadable) or gh exited 0 with output that is not the JSON asked for (gh_output_unreadable)
    S->>S: base = --base, else the remote's default branch
    S--xC: EXIT refused [policy_] policy_protected_branch - head is main, master or a default branch
    S--xC: EXIT refused [policy_] policy_base_is_head - the base is the head itself

    Note over S,R: 5. send the branch - the first change outside the workspace
    S->>R: git push --set-upstream origin head (never forced)
    S--xC: EXIT failed [step_] step_push_rejected, step_push_failed
    S->>R: git ls-remote --heads origin head
    S--xC: EXIT failed [step_] step_unconfirmed - the branch is not on the remote at the workspace's head commit

    Note over S,G: 6. look up an open review for the head, in the target repository
    S->>G: gh pr list --repo H/O/N --head head --state open
    G-->>S: open reviews whose head is the branch (fork reviews ignored)
    S--xC: EXIT failed [step_] step_probe_failed - a failed or unreadable look-up is never read as none
    S--xC: EXIT failed [step_] step_probe_ambiguous - several open reviews and not exactly one on the base
    alt one open review - reused, nothing created or edited
        S->>S: carry that review into 8, its own base becomes the answer's base
    else no open review - 7. create
        S->>R: git fetch origin base, then count the commits the base lacks
        S--xC: EXIT failed [step_] step_probe_failed - the base cannot be read or compared
        S--xC: EXIT refused [policy_] policy_nothing_to_deliver - the branch holds nothing the base lacks (known gap - it was already sent in step 5, so it stays on the remote)
        S->>G: gh pr create --repo H/O/N --head head --base base --title T --body-file B
        G->>R: create one review
        S--xC: EXIT failed [step_] step_create_failed - gh pr create failed without the EMU denial
        opt only on the EMU denial (Enterprise Managed User and createPullRequest in one output)
            S->>G: gh api -X POST repos/O/N/pulls with title, head, base and the body from file B
            G->>R: create one review
            S--xC: EXIT failed [step_] step_rest_fallback_failed - the REST attempt opened no review
        end
        Note over S,G: after a failed creation the step looks once more and reuses a review opened meanwhile
    end

    Note over S,G: 8. confirm against observable state
    S->>R: git ls-remote --heads origin head - the branch at the workspace's head commit
    loop confirmation_attempts look-ups, confirmation_interval_seconds apart
        S->>G: gh pr list --repo H/O/N --head head --state open - the reused review by number, a new one on the base
    end
    S--xC: EXIT failed [step_] step_probe_failed - the read-back cannot be read
    S--xC: EXIT failed [step_] step_probe_ambiguous - several reviews on the base
    S--xC: EXIT failed [step_] step_unconfirmed - the branch or the review cannot be seen after it was reported

    Note over S: at any step
    S--xC: EXIT failed [step_] step_timed_out - the one deadline of the whole call (step_time_limit_seconds) passed, a command still running is killed with its process group
    S--xC: EXIT failed [step_] step_awaited_input - a git, gh or ssh call failed and its output holds an awaited_input_markers entry (case ignored), it asked for input no person can give
    S--xC: EXIT failed [step_] step_internal_error - an unexpected error, answered instead of a traceback

    Note over C,S: 9. the one answer
    S-->>C: one JSON answer, exit 0 - opened (path_used cli or rest) or reused, pr_number and pr_url from the read-back
```

Parent: [Build Orchestration — Epic & Ticket Dispatch Sequencing](../components/build-orchestration.md)

See also: [Shared Blocks — Install-Time Fill and Identity Check](c3-037-shared-block-install-and-identity-check-components.md)
(how the routes that call this step share code at install time).

## How exits are written

Every point where a call can end refused or failed is one dashed arrow with a cross, from the
step back to the caller, in this form:

```text
S--xC: EXIT <status> [<family>_] <reason_code>, <reason_code> - <condition>
```

- `<status>` is `refused` or `failed`.
- `<family>_` is the family the status has in `status_families` of `config/open_pr_step.json`:
  `refused` is `[policy_]` and `failed` is `[step_]`.
- Every reason code named on the line exists in that family's `reason_codes` list today.
- An EXIT arrow is the call's one JSON answer (exit status 1). Nothing after it runs.

The one success arrow is the plain dashed reply at step 9. It carries `opened` or `reused`,
which have no reason-code family.

## Exits by step

| Step | Status | Family | Reason codes drawn |
|---|---|---|---|
| 1 contract | failed | `step_` | `step_config_unreadable` |
| 1 options and inputs | refused | `policy_` | `policy_unknown_option`, `policy_workspace_invalid`, `policy_title_missing`, `policy_body_file_missing`, `policy_body_file_not_found`, `policy_body_file_unreadable`, `policy_body_file_empty` |
| 1 work tree | failed / refused | `step_` / `policy_` | `step_git_unavailable` / `policy_workspace_invalid` |
| 1 install configuration | failed / refused | `step_` / `policy_` | `step_config_unreadable` / `policy_account_config_invalid` |
| 1 head branch | refused | `policy_` | `policy_detached_head` |
| 2 target repository | refused / failed | `policy_` / `step_` | `policy_no_remote` / `step_repo_unresolved`, `step_auth_status_unreadable` |
| 3 account | failed / refused | `step_` / `policy_` | `step_gh_unavailable`, `step_auth_status_unreadable` / `policy_account_not_logged_in`, `policy_account_mismatch` |
| 4 default branch | failed / refused | `step_` / `policy_` | `step_default_branch_unreadable`, `step_gh_output_unreadable` / `policy_protected_branch`, `policy_base_is_head` |
| 5 push | failed | `step_` | `step_push_rejected`, `step_push_failed`, `step_unconfirmed` |
| 6 look-up | failed | `step_` | `step_probe_failed`, `step_probe_ambiguous` |
| 7 create | failed / refused | `step_` / `policy_` | `step_probe_failed`, `step_create_failed`, `step_rest_fallback_failed` / `policy_nothing_to_deliver` |
| 8 read-back | failed | `step_` | `step_probe_failed`, `step_probe_ambiguous`, `step_unconfirmed` |
| any step | failed | `step_` | `step_timed_out`, `step_awaited_input`, `step_internal_error` |

Every code of the contract's `reason_codes` is drawn at least once.

`step_awaited_input` can end any step that starts a git, gh or ssh call. Every child runs with
standard input closed, `GIT_TERMINAL_PROMPT=0` and `GH_PROMPT_DISABLED=1`, so a call that would
ask a person fails instead of waiting. The step answers `step_awaited_input` only when that
failed call's output holds an entry of `awaited_input_markers` in `config/open_pr_step.json`,
compared without regard to case. A failed call whose output holds no marker keeps the code of the
step it failed in.

One deadline, `step_time_limit_seconds`, starts with the call. It is shared by every child and by
the pauses between the read-back look-ups, not restarted per command.

A gh call that exits 0 but prints something the step cannot read ends `step_gh_output_unreadable`
only where the step asks gh for JSON of a fixed shape, the default branch in step 4. The review
look-ups of steps 6 to 8 end `step_probe_failed` in that case.

## What the diagram deliberately leaves out

- **No merge.** The step never calls gh's merge or auto-merge, and never edits, closes,
  reopens, readies or drafts a review. Merging stays with finalize.
- **No question to a person.** No arrow goes to a person. Every outcome is the one answer.
- **No text written by the step.** The title and the body file come from the caller. The step
  reads the body file to check it and passes its path to gh, or its contents to the REST
  attempt. It never composes a title or a description.

## Built step and notes: where they differ

The diagram follows `templates/scripts/open_pr.py` (`_deliver`) as built on 2026-12-23, numbered
by the ORDER OF ONE CALL in BO-4500c-4's notes. Three places differ in detail:

| Notes | As built |
|---|---|
| 3. settle the account | No separate gh probe. The first gh call shows whether gh can run, and any later gh call that cannot start ends `step_gh_unavailable` too. |
| 4. read the default branch, refuse a protected head | The default branch is read twice: from the remote (`git ls-remote --symref`), which picks the base, and from the hosting service (`gh repo view`), which only widens the set of protected branches. Both reads come before the refusal. |
| 7. if none: create | Before creating, the step refuses a branch that holds nothing the base lacks (`policy_nothing_to_deliver`, BO-4500c-3-iv), judged against the base as the remote holds it. This is the notes' known gap: the branch was sent in step 5, so it is on the remote when it is refused. |

A title given with `--title-file` that is not found, cannot be read or is empty is refused
`policy_title_missing`, the one title code the contract holds; the reason names the file.

## Legend

| Element | Meaning |
|---|---|
| Participant box | One party to the call: the caller, the step, gh, and the remote (origin for git, the hosting service for gh) |
| Numbered solid arrow (`->>`) | A request or a child call, in time order |
| Arrow from the step to itself | The step reading or deciding on its own, with no other party involved |
| Dashed arrow (`-->>`) | A reply. From the step to the caller, the success answer |
| Dashed arrow with a cross (`--x`) | An EXIT: the call ends refused or failed with its one answer |
| `Note over` | The step number from BO-4500c-4's notes, or a condition that holds for every call |
| `alt` / `else` | Reuse or create. Exactly one happens |
| `opt` | The REST attempt, only on the EMU denial of `createPullRequest` |
| `loop` | The confirming read-back: `confirmation_attempts` look-ups, `confirmation_interval_seconds` apart |

## Cross-Links

- Component page: [Build Orchestration — Epic & Ticket Dispatch Sequencing](../components/build-orchestration.md)
- Call order: BO-4500c-4 notes, ORDER OF ONE CALL
  (`docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500c-4.yaml`)
- Answer contract: `config/open_pr_step.json`

<!--
====================================================================
DECISION HISTORY
====================================================================
- 2026-12-22 [architecture-diagram-author, BO-4500c-4-vii]: Initial creation. Numbered c3-041
  by scripts/next_diagram_seq.py 3 at publish time (no c3-041 on any local or remote-tracking
  branch). Drawn under the standing scaffold-free pass, decision dec-b10271ebb40b9eaa, as c3-034
  and c3-036 were: scripts/scaffold/new_arch_doc.py does not exist in this tree, so the
  frontmatter and the Legend were authored by hand. The frontmatter takes the shape of c3-037
  except parent:, replaced by root: true as on c3-034: check-mermaid-parent-link
  (ARCH-LEVEL-ORDER) refuses the L3 component page as parent of an L3 diagram. The page still
  lists this diagram in its children: and links it, and the prose Parent: line stays. Steps 1 to 5 follow open_pr.py as built; steps 6 to 8 follow BO-4500c-4's
  notes and the code present on the branch, naming only codes that exist in
  config/open_pr_step.json.
- 2026-12-23 [documentation review against the built step, BO-4500c-4-vii]: Steps renumbered to
  the notes (2 is the target repository, not a gh probe). Drawn: GH_PROMPT_DISABLED=1 beside
  GIT_TERMINAL_PROMPT=0, step_awaited_input (marker match, case ignored), the one deadline for the
  whole call, step_gh_output_unreadable only on the default-branch read, the reused review's base
  becoming the answer's base, and the known gap that policy_nothing_to_deliver comes after the push.
  step_repo_unresolved no longer says a configured repository replaces origin: origin must parse.
- 2026-12-22 [BO-4500c-4 build]: Redrawn to the step as built for -4-i .. -4-vi: look-up and
  read-back faults are step_probe_failed only, fork reviews ignored, the EMU denial needs both
  markers, a failed creation looks once more for a review opened meanwhile, confirmation checks
  the remote branch at the head commit and spaces its look-ups, and an unreadable title file is
  policy_title_missing.
====================================================================
-->
