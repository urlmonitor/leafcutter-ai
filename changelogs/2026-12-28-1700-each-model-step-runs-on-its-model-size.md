---
title: "Each model step of a kernel run runs on the model size set for it"
date: "2026-12-28"
time: "17:00"
type: manual
components:
  - build_orchestration
summary: "The model size of a step was recorded and never applied; each step now runs on its size, the run records what was asked for and which model answered, and no other model steps in."
description: "model_steps.json says which Claude model and effort each size stands for. Every shipped step starts on standard, which is sonnet with medium effort, instead of the account's default model."
breaking: false
---

## Entry

A model step of a build or planning run now asks Claude for the model and effort of its size. Before, every step ran on the account's default model.

- `fast` is haiku, `standard` is sonnet and `smart` is opus, all with medium effort. Every shipped step is `standard`. The new `models` block in `kernel/graphs/model_steps.json` says so; an override settings file can replace single sizes.
- The step's record shows the size, model and effort asked for beside the model that answered. A reply that names no model leaves the answering model unknown.
- An unknown size is refused before any model is called, in planning runs too. So is a word that names no model and a mistyped provider key in `models`. A continued or answered run whose settings became unusable stops restartably with the same refusal.
- A model Claude refuses, or an answer of another model, stops the step restartably and names both. Claude Code's own model fallbacks and its replacement of retired names are switched off for these calls. A full model name is answered only by that model, with or without a date suffix.
- A settings file that gives a `claude` step a size other than these three is now refused.
- `leafcutter agent run` asks for no model, as before.
