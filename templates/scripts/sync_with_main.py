#!/usr/bin/env python3
"""
MODULE: sync_with_main
GOAL: The shared catch-up step: bring the current branch up to date with origin's default branch
    through one merge commit (never a rebase, squash or fast-forward), audit that the result
    keeps every line of the shared line as just fetched, and print ONE JSON answer on stdout.
BUSINESS CONTEXT: BO-4500d. Every route (finalize, fast-lane close, quick-fix, a person at the
    command line) catches up the same way, so a fix lands once. The step refuses rather than
    silently lose main's code: it fetches into the very ref it audits, audits before committing,
    stops on shared-line deletions, leaves a conflicted merge in progress for the resolver, and
    runs the workspace's commit checks, which no option or environment value can switch off.
ARCHITECTURE: Stdlib only; run as `python sync_with_main.py [--workspace DIR]`. Vocabulary from
    config/sync_step.json (sync_step_config); git through sync_step_git; audit in
    sync_step_audit; repository state in sync_step_state; wording and parsing in
    sync_step_checks. Early exits are Outcome exceptions; the answer is composed in full before
    anything is written to stdout. The step never pushes, resets, restores, stashes, cleans or
    aborts. Exit 0 for up_to_date and merged, 1 for any other composed answer.

DECISION HISTORY:
  - 2026-12-21 [python-coder/BO-4500d-1..5]: Created from the CLAUDE.md "Post-origin/main-merge
    diff audit" recipe (hardened copy), KI-BO-20260909's fetch finding and FIN-100h's
    unrecognised-answer rule; not finalize Step 2's ordering or pull-request.md's abort.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import sync_step_audit as audit
import sync_step_checks as checks
import sync_step_config as cfg
import sync_step_state as state
from sync_step_git import Git, Outcome, Refuse, classify, quote, scrubbed_env


class Step:
    """One call of the catch-up: gathers the answer while the checks and the merge proceed."""

    def __init__(self, config: dict, env: dict, ignored: list[str]) -> None:
        self.config, self.env = config, env
        self.answer = cfg.blank_answer(config)
        self.answer["skip_request_ignored"] = ignored
        self.git: Git | None = None
        self.gitdir = ""
        self.head = ""
        self.branch = ""
        self.shared = ""
        self.commits: list[str] = []
        self.pending = False
        self.continuation = False

    # ---- locating the workspace and judging the state before any fetch -------------------------
    def locate(self, workspace: str | None) -> None:
        """Resolve the working tree; refuse when the directory is not inside one."""
        base = os.path.abspath(workspace or ".")
        probe = Git(base if os.path.isdir(base) else "/", self.env)
        res = probe.run("rev-parse", "--show-toplevel", "--absolute-git-dir")
        gone = not os.path.isdir(base) or "not a git repository" in res.err or "work tree" in res.err
        if res.rc != 0 and gone:
            raise Refuse("policy_outside_workspace", f"{base} is not inside a git working tree; name the workspace "
                         "with --workspace.")
        lines = res.out.splitlines()
        if res.rc != 0 or len(lines) < 2:
            raise Refuse("step_vcs_error", f"git rev-parse failed: {quote(res.err or res.out)}")
        self.answer["workspace"] = lines[0]
        self.gitdir = lines[1]
        self.git = Git(lines[0], self.env)

    def read_state(self) -> None:
        """Read HEAD and decide whether a merge in progress is this step's own continuation."""
        self.head = self.git.ok("rev-parse", "--verify", "-q", "HEAD^{commit}")
        self.answer["head_before"] = self.head
        self.continuation = state.is_own_merge(self.gitdir, self.head)
        self.pending = self.continuation
        problem = state.foreign_operation(self.gitdir, self.head)
        if problem:
            raise Refuse("policy_foreign_operation_in_progress", f"Nothing was changed: {problem}.")

    def read_branch(self) -> None:
        """The current branch; refuse on no branch."""
        res = self.git.run("symbolic-ref", "-q", "--short", "HEAD")
        if res.rc != 0 or not res.out.strip():
            raise Refuse("policy_detached_head", "The workspace is on no branch (detached HEAD); check out a branch "
                         "before catching up.")
        self.branch = res.out.strip()
        if self.branch in ("main", "master"):
            self.protect(f"{self.branch} is a protected branch")

    def protect(self, why: str) -> None:
        """Refuse a catch-up into a protected line."""
        raise Refuse("policy_protected_branch", f"The current branch {self.branch}: {why}; the catch-up step never "
                     "merges into it. Switch to a feature branch.")

    def read_default_branch(self) -> str:
        """Origin's default branch, read from origin (never hard-coded, no fallback)."""
        if self.git.run("remote", "get-url", "origin").rc != 0:
            raise Refuse("policy_no_origin_remote", "The workspace has no remote named origin, so there is no shared "
                         "line to catch up with.")
        res = self.git.run("ls-remote", "--symref", "origin", "HEAD", net=True)
        if res.rc != 0:
            raise Refuse("step_fetch_failed", f"The fetch from origin failed: {quote(res.err)}")
        found = re.search(r"^ref: refs/heads/(.+?)\tHEAD$", res.out, re.M)
        if not found:
            raise Refuse("step_default_branch_unreadable", "The default branch of origin could not be read (origin "
                         "did not report one); there is no fallback to main.")
        if found.group(1) == self.branch:
            self.protect("is origin's default branch")
        self.shared = f"origin/{found.group(1)}"
        self.answer["shared_line"] = self.shared
        return found.group(1)

    def refuse_dirty(self) -> None:
        """Refuse tracked changes outside the merge (never stash, never restore)."""
        paths = state.outside_merge_changes(self.git, self.continuation)
        if paths:
            raise Refuse("policy_dirty_tree", f"Tracked files have changes outside the merge: "
                         f"{checks.short_list(paths)}; commit or discard them yourself, the step never stashes.")

    def fetch(self, default: str) -> str:
        """Fetch the default branch into the very ref the audit reads; return the fetched tip."""
        ref = f"refs/remotes/origin/{default}"
        res = self.git.run("fetch", "--no-tags", "origin", f"+refs/heads/{default}:{ref}", net=True)
        if res.rc != 0:
            code = "step_shared_line_missing" if "couldn't find remote ref" in res.err else "step_fetch_failed"
            raise Refuse(code, f"The fetch from origin failed: {quote(res.err)}")
        tip = self.git.run("rev-parse", "--verify", "-q", f"{ref}^{{commit}}").out.strip()
        if not tip:
            raise Refuse("step_shared_line_missing", f"Origin has no branch {default} to catch up with (the shared "
                         "line is missing).")
        self.answer["judged_against"] = tip
        return tip

    # ---- the catch-up proper ---------------------------------------------------------------------
    def catch_up(self, tip: str) -> None:
        """Merge *tip* when it is not yet contained; audit either way."""
        tip_tree = self.git.ok("rev-parse", f"{tip}^{{tree}}")
        base = self.git.run("merge-base", "HEAD", tip)
        if base.rc == 1 and not base.out.strip():
            raise Refuse("policy_unrelated_history", f"{self.branch} and {self.shared} share no commit (unrelated "
                         "histories); the step never merges unrelated histories.")
        if base.rc not in (0, 1):
            raise Refuse(classify(base.err), f"git merge-base failed: {quote(base.err)}")
        if self.git.run("merge-base", "--is-ancestor", tip, "HEAD").rc == 0:
            self.audit_result(tip, tip_tree, self.git.ok("rev-parse", "HEAD^{tree}"))
            return
        self.require_checks()
        self.start_merge(tip)
        self.finish_merge(tip, tip_tree)

    def continue_merge(self, tip: str) -> None:
        """Finish the step's own merge in progress, then merge a newer tip if origin moved meanwhile."""
        merging = state.merge_head(self.gitdir)
        self.finish_merge(merging, self.git.ok("rev-parse", f"{merging}^{{tree}}"))
        if merging != tip:
            self.catch_up(tip)

    def require_checks(self) -> None:
        """Refuse when the workspace has no installed pre-commit check (core.hooksPath honoured)."""
        res = self.git.run("rev-parse", "--git-path", "hooks/pre-commit")
        hook = Path(self.git.cwd) / res.out.strip() if res.rc == 0 and res.out.strip() else None
        if hook is None or not hook.is_file() or not os.access(hook, os.X_OK):
            raise Refuse("policy_checks_not_installed", "The workspace's commit checks are not installed, and the "
                         "step never records a merge commit without them; ask the workspace maker for the workspace "
                         "again.")

    def message(self, tip: str) -> str:
        """The merge commit message: names the shared line and the full id of the merged tip."""
        return f"Merge {self.shared} ({tip}) into {self.branch}"

    def start_merge(self, tip: str) -> None:
        """Start the merge without committing; keep it in progress and record it as the step's own."""
        # Merge by the remote-tracking name (just updated by the fetch) so git writes its usual
        # conflict labels; the MERGE_HEAD check below proves it merged exactly the fetched tip.
        res = self.git.run("merge", "--no-commit", "--no-ff", "-m", self.message(tip), self.shared)
        if state.merge_head(self.gitdir) != tip:
            clash = checks.untracked_clash(res.err)
            if clash:
                raise Refuse("policy_untracked_in_the_way", f"Untracked files stand in the way of the merge: "
                             f"{checks.short_list(clash)}; move or remove them first.")
            raise Refuse(classify(res.err), f"git merge failed: {quote(res.err or res.out)}")
        self.pending = True
        state.write_record(self.gitdir, tip, self.head, state.unmerged_paths(self.git))

    def refuse_unresolved(self, tip: str) -> None:
        """Answer conflict while paths are unmerged or a staged resolution still holds markers."""
        unmerged = state.unmerged_paths(self.git)
        recorded = (state.read_record(self.gitdir) or {}).get("conflicted_files", [])
        markers = state.marker_files(self.git, [p for p in recorded if p not in unmerged])
        if not unmerged and not markers:
            return
        files = sorted({*unmerged, *markers})
        code = "conflict_markers_remain" if markers else "conflict_unmerged_paths"
        what = "still hold conflict markers although staged as resolved" if markers else "are in conflict"
        self.answer.update(conflicted_files=files, base_branch=self.shared, head_branch=self.branch,
                           check_sources_changed=self.sources(tip))
        raise Outcome("conflict", code, f"The merge of {self.shared} left {checks.short_list(files)} unresolved: they "
                      f"{what}. The merge stays in progress; resolve and stage the files, then call the step again.")

    def sources(self, tip: str) -> list[str]:
        """Check-source paths the merge brings in, from the configured locations."""
        return checks.check_sources(self.git, tip, self.config["check_source_locations"])

    def audit_result(self, tip: str, tip_tree: str, result_tree: str) -> None:
        """Audit the result against the tip; answer deletions_found on a loss of shared content."""
        found = audit.run(self.git, tip, tip_tree, result_tree)
        self.answer.update(audit=found.figures, own_deletions=found.own)
        if not found.shared:
            return
        self.answer.update(deleted_shared_content=found.shared,
                           check_sources_changed=self.sources(tip) if self.pending else [])
        raise Outcome("deletions_found", "deletions_of_shared_content",
                      f"The result would lose content of {self.shared} as just fetched: "
                      f"{checks.describe_entries(found.shared)}; nothing was recorded. Restore that content, stage "
                      "it and call the step again.")

    def finish_merge(self, tip: str, tip_tree: str) -> None:
        """Conflicts, then the audit, then the merge commit with the workspace's checks."""
        self.refuse_unresolved(tip)
        audited = self.git.ok("write-tree")
        self.audit_result(tip, tip_tree, audited)
        self.answer["check_sources_changed"] = self.sources(tip)
        self.require_checks()
        res = self.git.run("commit", "-m", self.message(tip), merge_err=True)
        if res.rc != 0:
            self.commit_failed(res.out)
        self.head = self.git.ok("rev-parse", "HEAD")
        self.commits.append(self.head)
        self.pending = False
        state.remove_record(self.gitdir)
        self.reaudit_committed(tip, tip_tree, audited)

    def reaudit_committed(self, tip: str, tip_tree: str, audited: str) -> None:
        """A commit check may edit the index: audit the tree actually committed when it differs."""
        committed = self.git.ok("rev-parse", "HEAD^{tree}")
        if committed == audited:
            return
        found = audit.run(self.git, tip, tip_tree, committed)
        self.answer.update(audit=found.figures, own_deletions=found.own)
        if found.shared:
            self.answer["deleted_shared_content"] = found.shared
            raise Refuse("step_committed_tree_lost_shared_content",
                         f"The merge commit {self.head} lost content of {self.shared} as just fetched: "
                         f"{checks.describe_entries(found.shared)}. The commit is kept (the step never resets or "
                         "amends); restore that content in a new commit.")

    def commit_failed(self, output: str) -> None:
        """Classify a refused merge commit: a locked index or git failure is a refusal, a check is hook_failed."""
        if classify(output) == "step_index_locked" or not checks.is_check_failure(output):
            raise Refuse(classify(output), f"git commit failed: {quote(output)}")
        name = checks.hook_name(output)
        raise Outcome("hook_failed", "check_failed", f"The workspace's commit check {name} refused the merge commit. "
                      "The merge stays in progress with the shared line's changes in place; fix the cause, stage it "
                      "and call the step again.", hook_name=name, failing_files=checks.failing_files(self.git, output),
                      hook_output=output)

    # ---- the whole call ----------------------------------------------------------------------------
    def execute(self, argv: list[str]) -> None:
        """Every check and action of one call, in order; ends by returning (success) or raising Outcome."""
        workspace, _wants_help, unknown = checks.parse_args(argv)
        if unknown is not None:
            raise Refuse("policy_unknown_option", f"The option {unknown} is not accepted: the catch-up step takes "
                         "only --workspace and never rebases, skips checks or allows unrelated histories.")
        self.locate(workspace)
        self.read_state()
        self.read_branch()
        default = self.read_default_branch()
        self.refuse_dirty()
        tip = self.fetch(default)
        if self.continuation:
            self.continue_merge(tip)
        else:
            self.catch_up(tip)

    def compose(self, outcome: Outcome | None) -> dict:
        """The one answer: success is merged when this call recorded a merge commit, else up_to_date."""
        answer = self.answer
        if outcome is None:
            answer["status"] = "merged" if self.commits else "up_to_date"
            answer["merge_sha"] = self.commits[-1] if self.commits else None
        else:
            answer.update({k: v for k, v in outcome.fields.items() if k in answer})
            answer.update(status=outcome.status, reason_code=outcome.code, reason=outcome.reason)
        answer["merge_commits"] = list(self.commits)
        answer["merge_in_progress"] = self.pending
        return answer

    def run(self, argv: list[str]) -> dict:
        """Parse the options, execute, and compose the answer whatever happens."""
        outcome: Outcome | None = None
        try:
            self.execute(argv)
        except Outcome as stop:
            outcome = stop
        except Exception as exc:  # noqa: BLE001 - last resort: still compose one refused answer
            print(f"[sync_with_main] unexpected error: {exc!r}", file=sys.stderr)
            outcome = Refuse("step_vcs_error", f"The step hit an unexpected error: {exc}")
        if outcome is not None:
            print(f"[sync_with_main] {outcome.status} {outcome.code}: {outcome.reason}", file=sys.stderr)
        return self.compose(outcome)


def main(argv: list[str] | None = None) -> int:
    """Run the step and print its one answer; exit 0 only for up_to_date and merged."""
    args = sys.argv[1:] if argv is None else argv
    if "--help" in args or "-h" in args:
        print(checks.USAGE)
        return 0
    try:
        config = cfg.load()
    except cfg.ConfigError as exc:
        answer = {"status": "refused", "reason_code": "step_config_unreadable",
                  "reason": f"The step's vocabulary file could not be used: {exc}. Nothing was fetched or merged."}
        print(f"[sync_with_main] {answer['reason']}", file=sys.stderr)
        sys.stdout.write(json.dumps(answer) + "\n")
        return 1
    env, ignored = scrubbed_env()
    answer = Step(config, env, ignored).run(args)
    sys.stdout.write(json.dumps(answer) + "\n")
    return 0 if answer["status"] in config["success_statuses"] else 1


if __name__ == "__main__":
    sys.exit(main())
