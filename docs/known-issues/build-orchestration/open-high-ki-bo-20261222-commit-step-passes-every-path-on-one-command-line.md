---
title: "KI-BO-20261222-commit-step-passes-every-path-on-one-command-line — the shared commit step takes its file list only as command-line arguments and hands every path to git on one command line, so on Windows a large commit (a 476-path merge, 35,199 bytes of paths) is refused step_vcs_error and cannot be committed through the step at all"
description: "high on Windows (Linux unaffected) — observed 2026-12-22 on Windows 11 while committing a merge of origin/main into a long-lived branch. Called directly, bash refused 'Argument list too long'; called in-process, the step answered refused / step_vcs_error 'cannot run git: [WinError 206]'. The step has no paths-file option. Cited on origin/main d857edf7c."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/README.md
  - docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/BO-4500a-1.yaml
  - templates/agents/commit.md
---

# KI-BO-20261222-commit-step-passes-every-path-on-one-command-line — a large commit cannot go through the shared commit step on Windows

> Filed 2026-12-22. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`high`); the original grading is the
> `**Severity:**` line below.

- **Severity:** high (a workflow step cannot run; a workaround exists), Windows only. Any commit whose path list is longer than
  the Windows process command-line limit (CreateProcess, 32,767 characters) cannot be committed
  through the shared commit step. A merge of `origin/main` into a long-lived branch reaches that size
  easily, and a merge cannot be split into smaller commits without losing its second parent. The step
  is the only commit route the commit agent and the build routes use, so a large merge cannot be recorded locally; the branch itself can still land (see Workaround). Linux and
  macOS allow far longer command lines (about 2 MB), so they are not affected at this size.
- **Status:** open, no AC. The step is owned by BO-4500a-1 (`declared_files` names
  `templates/scripts/commit_changes.py`).
- **Occurrences:** 1
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where:** cited on `origin/main` `d857edf7c`:
  - `templates/scripts/commit_changes.py:321` (`_commit_in_private_index`), the line that builds the
    git argv with every named path:
    `_git_out(["update-index", "--add", "--remove", "--", *named, *parents], root, env)`
  - The same pattern, every path as one argument each, also appears at
    `commit_changes.py:261` (`_sync_shared_index`: `["reset", "-q", "--", *paths]`),
    `commit_changes.py:283` (`_content_ids`: `["hash-object", "--", *present]`) and
    `commit_changes.py:409` in the check-retry path (`["update-index", "--add", "--remove", "--", *rewritten]`). Fixing only line 321
    moves the failure to the next of these.
  - `templates/scripts/commit_step_base.py:123` (`git`): turns the `OSError` from `subprocess.run`
    into `StepRefusal("step_vcs_error", f"cannot run git: {exc}")`, which is the answer observed.
  - `commit_changes.py:125` (`parse_args`): the only inputs are `--message-file`, `--workspace`,
    `--supervised`, `--run`, `--ac-id` and positional paths. There is no option that reads the
    path list from a file or from standard input.
  - `templates/agents/commit.md` (call lines under the step's usage): the commit agent passes the
    list as `<path-1> <path-2> ...` on its own command line, so it hits the same limit one level up.

## Symptom

Observed 2026-12-22 on Windows 11, committing a merge of `origin/main` into a long-lived branch. The
merge touched 476 paths; the path list alone was 35,199 bytes.

1. The commit agent called the step directly from bash with all 476 paths as arguments. Bash refused
   before the step started: `Argument list too long`.
2. The step was then called in-process (Python, `run(argv)`), so the list reached it. It answered:
   `status: refused`, `reason_code: step_vcs_error`,
   `reason: "cannot run git: [WinError 206] Der Dateiname oder die Erweiterung ist zu lang"`
   (the German Windows text for "The filename or extension is too long").
3. Nothing was committed. With no way to pass the list in smaller pieces, and a merge that must be one
   commit, the only way out was `git merge --abort`. The branch could not take `origin/main`.

## Mechanism

The step builds a private index from HEAD and the named paths, then runs `git commit` against it. Each
git call that needs the path list gets it as separate argv entries after `--`. On Windows, Python's
`subprocess` joins argv into one command-line string for `CreateProcess`, which refuses anything over
32,767 characters with `ERROR_FILENAME_EXCED_RANGE` (206). `commit_step_base.git` catches the
`OSError` and reports it as `step_vcs_error`, which reads like a broken git rather than a too-long
list.

The step's own interface has the same limit: the path list can only arrive as positional arguments,
so a caller that launches the step as a process (the commit agent, a build route) cannot hand it a
large list either.

## Detection

- Answer `refused` with `reason_code: step_vcs_error` and a reason containing `WinError 206`.
- Or the caller's shell refuses the call with `Argument list too long` before the step prints any
  JSON.
- Check: sum the path lengths (plus one separator each); over about 32,000 characters on Windows
  will fail.

## Workaround

None through the step. What worked on 2026-12-22: abort the merge, after confirming the staged
merge had no conflicts and changed nothing of main's (diff it against `origin/main` first); push
the branch without the merge; let the pull request's "Update branch" (a server-side merge) bring
main in when branch protection asks for it. This only helps when the merge is conflict-free.
Not tried, and it skips the step's guarantees (named-path staging, check handling, attribution):
a person recording the merge by hand with plain git.

## Fix direction

1. **Git side:** give git the path list through a file or standard input instead of argv.
   `git reset` takes `--pathspec-from-file=<file>` (with `--pathspec-file-nul`);
   `git update-index` takes `-z --stdin`; `git hash-object` takes `--stdin-paths`. Keep
   `GIT_LITERAL_PATHSPECS=1` where it is set today. Apply this at every call listed under **Where**,
   not only line 321.
2. **Step interface:** accept a paths file (for example `--paths-file FILE`, NUL- or
   newline-separated), and let the commit agent template and the build routes use it, so the list
   never goes on a command line. Positional paths stay for small calls.
3. **A merge keeps its parents:** the fix must still produce a single commit whose parents are HEAD
   and `MERGE_HEAD`. Do not "fix" this by batching the list into several commits.
4. **Test:** a merge whose path list is over 32,767 characters (many long paths), committed through
   the step with a paths file, ends `committed` with two parents on Windows CI. The same list given
   positionally to the in-process `run()` also commits, which proves no internal git call puts the
   paths on argv.

**Pattern:** an interface that only works while its input stays small, with the size limit reported
as a different error (`step_vcs_error`) than the one that happened.
