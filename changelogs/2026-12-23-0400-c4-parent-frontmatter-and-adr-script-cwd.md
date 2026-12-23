---
title: The C4 diagram skill names the parent frontmatter rule; the ADR guide says where to run its scripts
date: "2026-12-23"
time: "04:00"
type: manual
components:
  - documentation_system
  - commit_guardian
summary: "write-c4-diagram now states that check-mermaid-parent-link needs parent: or root: true; adr-numbering.md says to run its scripts from the workspace root and no longer claims a collision-guard error passes."
description: "write-c4-diagram Section 6a only described the prose Parent: line and the parent's children: list, and told a parentless doc to skip Step A, which led straight into an ARCH-PARENT-MISSING refusal. It now names the frontmatter parent: field and root: true. docs/conventions/adr-numbering.md: the failure-mode table said a script error exits 0 with a warning, but check_adr_collision.py blocks (fail-closed); the Quick Reference now says to run both scripts from the workspace root, because they take the repository from the current directory."
breaking: false
---

## Entry

- `templates/skills/write-c4-diagram/SKILL.md` Section 6a: a mermaid doc needs `parent:` in its frontmatter, or `root: true` when it has no parent; otherwise `check-mermaid-parent-link` refuses it with `ARCH-PARENT-MISSING`.
- `docs/conventions/adr-numbering.md`: the "Script error" row now says the collision guard blocks; the Quick Reference says to run `adr_refs.py` and `check_adr_collision.py` from the workspace root.
