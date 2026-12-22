---
title: "Clearing a workspace on Linux removes a link to a folder instead of stopping on it"
date: "2026-12-15"
time: "08:30"
type: manual
components:
  - worktree_manager
  - build_orchestration
summary: "A workspace whose top held a link to a folder (seen as .gemini -> .leafcutter/gemini after a hand rebuild) could not be cleared on Linux or macOS: worktree.py remove stopped part-way with PROCESS_HOLDS_FILES 'could not delete .gemini: [Errno 20] Not a directory', and every repeat stopped the same way until the link was deleted by hand. The ordered deletion chose os.rmdir for anything os.path.isdir reported, and isdir follows a link; rmdir removes a directory link only on Windows. On POSIX the link is now removed with os.unlink; Windows keeps os.rmdir. The link's target is never deleted, inside or outside the workspace."
description: "BO-4300e-2-xiv. templates/scripts/worktree_remove_checks.py delete_children_first. New test unit_tests/build_orchestration/test_bo_4300e_2_xiv.py runs the deployed maker's remove on a workspace holding a link to a folder inside it and a link to a folder outside it: the clear answers ok, nothing remains, and the outside folder's file is unchanged."
commits:
breaking: false
---

## Entry

Clearing a workspace no longer stops on Linux when the workspace holds a link to a folder. The
link is removed as a link, so the clearing finishes, and whatever the link pointed to is left
alone.
