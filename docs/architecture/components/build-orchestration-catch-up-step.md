---
title: "Catching Up With the Shared Line — One Step for Every Route (planned)"
description: "Component, sequence and state diagrams of the planned shared catch-up step sync_with_main.py: its callers, configuration and answer reader, the conflict hand-off and second call, and every state a catch-up can end in."
flight_level: L4-Code
status: active
type: reference
created: 2026-12-21
last_updated: 2026-12-21
components:
  - build_orchestration
  - git_vcs_operations
parent: docs/architecture/components/build-orchestration.md
related_docs:
  - docs/architecture/components/build-orchestration.md
  - docs/reference/sync-with-main-step.md
  - docs/how-to/catch-up-with-the-shared-line.md
---

# Catching Up With the Shared Line — One Step for Every Route (planned)

> **Parent document:** [build-orchestration.md](build-orchestration.md)

Every route brings its branch up to date with the shared line (`origin/main`, or whatever the
remote's default branch is) through one step, `templates/scripts/sync_with_main.py`. The step
fetches before it judges anything. It records the catch-up as a merge commit only, with the
workspace's commit checks running. It compares the result line by line with the shared line it
has just fetched, and it stops, naming each file, when any of the shared line's content would be
lost. Every call ends in exactly one JSON answer with one of six statuses: `up_to_date`,
`merged`, `conflict`, `deletions_found`, `hook_failed` or `refused`. The statuses, answer keys and
reason codes are listed in the [Sync-with-main step reference](../../reference/sync-with-main-step.md).

**Not built yet.** The step, its configuration file `config/sync_step.json` and its answer reader
`templates/scripts/sync_with_main_answer.py` are drawn as the BO-4500d acceptance criteria define
them (`docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500d*.yaml`).
When the built code differs from these drawings, the built names win and these diagrams must be
updated.

## Component diagram — the step, its callers and the conflict resolver (BO-4500d-1-vi)

```mermaid
C4Component
    title Catch-up step sync_with_main.py - callers, configuration, answer reader, conflict resolver

    Person(cli, "Person at the command line", "LIVE. Runs python scripts/sync_with_main.py --workspace PATH and reads the one JSON answer")

    Boundary(routes, "Graph nodes - PLANNED until each ADR-086 route L1 lands") {
        Component(fin, "finalize graph node", "PLANNED, ADR-086 route L1", "Catch-up that replaces finalize Step 2")
        Component(fl, "fast-lane / AC-driven build close step node", "PLANNED, ADR-086 route L1", "Catch-up before push")
        Component(qf, "quick-fix before-push node", "PLANNED, ADR-086 route L1", "Catch-up before push, Phase 7.1")
    }

    Container_Boundary(stepb, "Catch-up step - templates/scripts/ and config/, deployed to scripts/ and config/") {
        Component(step, "templates/scripts/sync_with_main.py", "Python, standard library only", "One component. Fetch, merge commit, additive-only audit, conflict hand-off. One JSON answer on stdout, six statuses")
        ComponentDb(cfg, "config/sync_step.json", "configuration file, checked against config/sync_step.schema.json", "answer_version 1, six statuses, every answer key, reason_code families and each family's caller action")
        Component(reader, "templates/scripts/sync_with_main_answer.py", "answer reader, Python function and CLI", "Turns one raw answer into continue, hand_off_resolver, hand_off_check or stop. An unrecognised answer is never continue")
    }

    Component(resolver, "conflict-resolver agent", "templates/agents/conflict-resolver.md, separate node", "Receives conflicted_files, base_branch, head_branch. Edits and git-adds the files, then stops. Never fetches, pushes, commits or aborts")
    Component(checks, "Workspace commit checks", "pre-commit hook installed in the workspace", "Run on the merge commit the step records. SKIP requests are dropped and listed in skip_request_ignored")
    System_Ext(remote, "Remote shared line origin/main", "git remote origin, default branch read from the remote. Read by the step, never written by it")

    Rel(cli, step, "runs the command, gets one JSON answer")
    Rel(fin, step, "runs the command as a subprocess, argument list, no shell, one JSON answer")
    Rel(fl, step, "runs the command as a subprocess, argument list, no shell, one JSON answer")
    Rel(qf, step, "runs the command as a subprocess, argument list, no shell, one JSON answer")
    Rel(step, cfg, "reads vocabulary at start, refuses if missing or invalid")
    Rel(reader, cfg, "reads the same statuses, families and answer_version")
    Rel(fin, reader, "imports, decides on the answer")
    Rel(fl, reader, "imports, decides on the answer")
    Rel(qf, reader, "imports, decides on the answer")
    Rel(fin, resolver, "conflict answer: conflicted_files, base_branch, head_branch")
    Rel(fl, resolver, "conflict answer: conflicted_files, base_branch, head_branch")
    Rel(qf, resolver, "conflict answer: conflicted_files, base_branch, head_branch")
    Rel(step, remote, "git fetch only - reads the shared line, never pushes")
    Rel(step, checks, "merge commit runs the checks, never no-verify")

    UpdateElementStyle(fin, $bgColor="#9e9e9e", $borderColor="#616161")
    UpdateElementStyle(fl, $bgColor="#9e9e9e", $borderColor="#616161")
    UpdateElementStyle(qf, $bgColor="#9e9e9e", $borderColor="#616161")
    UpdateRelStyle(fin, step, $lineColor="#9e9e9e", $textColor="#616161")
    UpdateRelStyle(fl, step, $lineColor="#9e9e9e", $textColor="#616161")
    UpdateRelStyle(qf, step, $lineColor="#9e9e9e", $textColor="#616161")
```

- **One step, two doors.** A graph node and a person run the same command,
  `sync_with_main.py --workspace PATH`, and get the same one JSON answer (BO-4500d-1). No workflow
  engine, shell-runner relay or agent runs the step or its git commands.
- **Grey is planned.** The three graph nodes are the callers the answer must serve. Each one adopts
  the step in its own ADR-086 route L1, which is outside BO-4500d. The person at the command line
  is live: that path needs no adoption once the step is built. The pull-request agent's pre-push
  conflict path is also a planned consumer of the conflict answer, and it belongs to the PR sibling
  slot of BO-4500.
- **The resolver is separate and stays local.** It receives only the conflict answer's three keys,
  unrenamed (the reader's `hand_off_resolver` payload, BO-4500d-1-ii). Its only effect is
  `git add` in the workspace. It has no relation to the remote.
- **The remote is read only.** The step's only contact with the remote is `git fetch`. Pushing
  stays with the caller.
- **The checks are a separate component.** The step's merge commit runs the workspace's own
  commit checks (BO-4500d-2). A refused check is `hook_failed`, not `refused`.

## Sequence diagram — a conflict, the resolver, the second call (BO-4500d-4-v)

```mermaid
sequenceDiagram
    autonumber
    participant Node as Graph node (PLANNED, ADR-086)
    participant Step as sync_with_main.py
    participant Remote as Remote origin (shared line)
    participant WS as Workspace repository (feature/x)
    participant Res as conflict-resolver agent
    participant Checks as Workspace commit checks

    Node->>Step: sync_with_main.py --workspace PATH (first call, argument list, no shell)
    Step->>Remote: git fetch, updates refs/remotes/origin/main
    Remote-->>Step: shared-line tip M1 (judged_against)
    Step->>WS: git merge of M1, no commit
    WS-->>Step: stopped on unmerged paths, merge left in progress
    Step-->>Node: status conflict, conflicted_files, base_branch, head_branch, merge_in_progress true
    Note over Node: sync_with_main_answer.py decides hand_off_resolver (reason_code conflict_unmerged_paths)
    Node->>Res: conflicted_files, base_branch, head_branch (unrenamed)
    Res->>WS: edits the conflicted files, git add
    Res-->>Node: stops - no commit, no abort, no fetch, no push
    Node->>Step: sync_with_main.py --workspace PATH (second call, same workspace)
    Step->>Remote: git fetch again
    Remote-->>Step: shared-line tip M1 (judged_against)
    Step->>WS: own merge recognised, checks the recorded files for markers and unmerged paths
    WS-->>Step: no marker, nothing unmerged
    Step->>WS: compares the merged result with the fetched shared line (two-dot audit)
    alt nothing of the shared line is lost
        Step->>Checks: git commit of the merge, parents F1 and M1, checks running
        alt checks pass
            Checks-->>Step: merge commit recorded
            Step-->>Node: status merged, merge_sha
        else checks refuse
            Checks-->>Step: check failed, nothing recorded
            Step-->>Node: status hook_failed, hook_name, failing_files, hook_output, merge_in_progress true
        end
    else shared-line content is lost
        Step-->>Node: status deletions_found, deleted_shared_content, merge_in_progress true
    end
    Note over Step,Res: The step's only message to the remote is git fetch. The resolver sends nothing to the remote.
```

- The conflict message carries the answer's real key names, which are also the
  conflict-resolver's input names: `conflicted_files`, `base_branch` (`origin/main`) and
  `head_branch` (`feature/x`) (BO-4500d-4).
- The resolver gets the hand-off only for `conflict_unmerged_paths`. A second call that still finds
  markers answers `conflict` with `conflict_markers_remain`, and the reader stops for a person, so a
  graph never loops (BO-4500d-4-i, BO-4500d-1-ii).
- If the shared line moved during the resolution, the second call records the M1 merge commit,
  then merges the newer tip as a first call would, all before it answers (BO-4500d-4-iii). The
  state diagram below shows that path.
- Neither `deletions_found` nor `hook_failed` records a commit. Both leave the merge in progress
  for a later call (BO-4500d-3, BO-4500d-2-iii).

## State diagram — the catch-up's states and transitions (BO-4500d-4-vi)

Each state carries the answer status it corresponds to (one of the six in `config/sync_step.json`)
and the `merge_in_progress` value a caller sees. Transitions marked "outside the step" are actions
a person takes. The step itself never aborts, restores, resets or stashes (BO-4500d-4-iv).

```mermaid
stateDiagram-v2
    state "between calls, no merge by the step in progress<br/>merge_in_progress false" as Idle
    state "fetched, inside a call<br/>refs/remotes/origin/main = judged_against<br/>a refusal after this point leaves the workspace here" as Fetched
    state "up to date<br/>status up_to_date, merge_in_progress false" as UpToDate
    state "merged<br/>status merged, merge_in_progress false" as Merged
    state "conflicted, merge in progress<br/>status conflict, merge_in_progress true" as Conflicted
    state "lost shared-line content, merge in progress<br/>status deletions_found, merge_in_progress true" as LostInMerge
    state "lost shared-line content, no merge in progress<br/>found when the branch already contained the shared line<br/>status deletions_found, merge_in_progress false" as LostNoMerge
    state "refused check, merge in progress<br/>status hook_failed, merge_in_progress true" as CheckRefused
    state "refused<br/>status refused, merge_in_progress true only if the step's own merge stays in progress" as Refused
    state second_call <<choice>>

    Idle --> Refused : call refused before the fetch (policy_ codes, foreign merge, rebase or cherry-pick in progress, config unreadable, fetch failed)
    Idle --> Fetched : call, the fetch succeeds
    Fetched --> Refused : refusal after the fetch (unrelated history, commit checks not installed, audit unreadable)
    Fetched --> UpToDate : shared line already contained, audit finds nothing lost
    Fetched --> LostNoMerge : shared line already contained, audit finds shared-line lines missing, no merge started
    Fetched --> Conflicted : merge stops on unmerged paths
    Fetched --> LostInMerge : merge clean, audit finds shared-line content lost
    Fetched --> CheckRefused : merge clean, audit clean, checks refuse the merge commit
    Fetched --> Merged : merge clean, audit clean, merge commit recorded with the checks running

    Conflicted --> second_call : second call, fetches again (files edited and staged)
    LostInMerge --> second_call : second call, fetches again (lost lines restored and staged)
    CheckRefused --> second_call : second call, fetches again (fix staged)
    Refused --> second_call : second call after a refusal on a continuation, merge still in progress

    second_call --> Conflicted : markers or unmerged paths still present, nothing recorded
    second_call --> Refused : unstaged change outside the merge, policy_dirty_tree, merge stays in progress
    second_call --> LostInMerge : audit finds shared-line content lost, nothing recorded
    second_call --> CheckRefused : checks refuse the merge commit
    second_call --> Merged : audit clean, merge commit recorded, shared line has not moved
    second_call --> Fetched : shared line moved between calls - own merge committed after an audit against the old tip, then the newer tip is merged as on a first call (never up to date from here)

    Conflicted --> Idle : person aborts the merge, outside the step
    LostInMerge --> Idle : person aborts the merge, outside the step
    CheckRefused --> Idle : check fails on the shared line's own content - person aborts the merge (outside the step), the fix lands on the shared line first, then a new call
    LostNoMerge --> Fetched : lost lines restored in an ordinary commit, then a new call
    Refused --> Idle : no merge was in progress - a person removes the cause, then a new call
    UpToDate --> Idle : call ends
    Merged --> Idle : call ends

    note right of CheckRefused
        Fixing the shared line's own content inside the merge
        is a two-dot deletion made inside the merge, so the
        second call answers deletions_found, never merged.
    end note

    note left of Refused
        Refused records nothing on the branch. A refusal made
        after the fetch has moved refs/remotes/origin/main.
        A refusal raised after the step started its merge
        (audit unreadable or empty, index locked, git error at
        the merge commit) leaves that merge in progress,
        merge_in_progress true; the step never aborts it.
    end note
```

- **Every state maps to the contract.** Seven states are answer statuses, two of them for
  `deletions_found` (with and without a merge in progress). `refused` reports
  `merge_in_progress` false, except when the step's own merge stays in progress: a continuation
  refused for a change outside the merge (BO-4500d-4-iv), or a refusal raised after the step started
  its merge, such as an unreadable audit (BO-4500d-1 contract: true when the call ends with a merge
  the step started). The other two
  states are the workspace between calls (`merge_in_progress` false) and the moment just after the
  fetch, which is what a refusal after the fetch leaves behind: the remote-tracking ref has moved,
  and nothing else has changed (BO-4500d-2-iv, BO-4500d-2-v).
- **The second call** is a continuation only when the step's own continuation record matches the
  commit git is merging. Any other merge, rebase or cherry-pick in progress is refused before the
  fetch, with `policy_foreign_operation_in_progress` (BO-4500d-4-ii). That includes a merge a
  person started after aborting the step's own merge.
- **The no-merge lost-content state** comes from the up-to-date path (BO-4500d-3-iii). No merge was
  started, so there is nothing to continue. The way forward is an ordinary commit that restores the
  lines, then a new call.
- **The way out of a refused check on the shared line's own content** is not a second call. A
  person aborts the merge, the fix lands on the shared line first, and a new call then merges the
  fixed tip (BO-4500d-2-iii).

## See Also

- [Build Orchestration](build-orchestration.md) — the parent component page.
- [Sync-with-main step reference](../../reference/sync-with-main-step.md) — statuses, answer keys and reason codes.
- [How to catch up with the shared line](../../how-to/catch-up-with-the-shared-line.md) — the command-line procedure.
