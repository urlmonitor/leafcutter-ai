---
title: "Your edits to shipped skills, agents, commands, hooks and workflows survive a rebuild"
date: "2026-12-24"
time: "21:30"
type: manual
components:
  - build_pipeline
  - commit_guardian
summary: "Where a project holds copies instead of links, a rebuild now keeps an item you edited in place and names it, instead of overwriting it without a word."
description: "BP-1500g-2-iii. An edit is told from an older package version by the record of the previous build. Items you did not edit are still updated. The commit check for changed outputs accepts exactly what the last build kept."
breaking: false
---

## Entry

On machines where the build installs copies instead of links, for example Windows, every rebuild used to replace edited skills, agents, commands, hooks and workflows with the package's version and said nothing.

Now the build keeps an edited item, copies it to its `.gemini` mirror and prints one line per item on every run: `collision: <item> -- resolves to adopter`. A skill is kept as a whole folder. Items you did not edit are still updated. The package's own version stays in the output root.

If there is no usable record of the previous build, an edit and an older version look the same. The build then keeps the item and names it, so it can stay outdated until someone looks at it.

The commit check for changed outputs (`check-output-drift`) used to say "run build.py" for such an item. It now accepts exactly the content the last build kept, prints a `KEPT` line, and still blocks anything edited after that build.
