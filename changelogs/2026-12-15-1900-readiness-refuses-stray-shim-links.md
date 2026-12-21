---
title: "A workspace with stray links at its shim paths is no longer reported ready"
date: "2026-12-15"
time: "19:00"
type: manual
components:
  - worktree_manager
  - build_orchestration
summary: "The workspace maker's readiness check now inspects shim paths (scripts/feedback, .claude/skills, .gemini, ...) and refuses an uncommitted link there, naming the paths and the remedy; its copy build keeps only links the project committed and replaces any other with a copy (BO-4300b-4-iii)."
description: "build_shim_env.kept_link keeps a shim link only when HEAD records it as a symlink with the same target. A new build phase (scripts/build_shim_paths.py, merged with the knowledge-sink declaration phase so build.py does not grow) publishes the build's shim list to <output_root>/config/shim_paths.json and git-ignores it. worktree_readiness reads that list, refuses uncommitted links at shim paths or at the folders holding them, and its not-ready answer (prove_ready and worktree_admin verify) names each path and says to remove the links or merge main. The build's phase label changes from 'Knowledge sink declaration' to 'Install declarations (knowledge sink, shim paths)'."
commits:
breaking: false
---

## Entry

A workspace should hold ordinary copies of the package's tools, never links. A single bare
build inside a workspace could still turn some of them into links, and the workspace maker
then kept those links for good while reporting the workspace as ready. That is how one
workspace ended up with feedback scripts that behaved differently from every other.

The maker now notices such links, says which paths they are, and its next build replaces them
with copies. Links a project deliberately commits, as DIAGraph does, keep working. A branch
created before this change still keeps the links in its own build; the maker's answer says to
merge main in that case.
