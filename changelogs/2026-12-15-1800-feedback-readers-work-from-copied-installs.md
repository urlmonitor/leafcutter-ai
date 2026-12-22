---
title: "The feedback readers work from a copied install"
date: "2026-12-15"
time: "18:00"
type: manual
components:
  - feedback_collector
summary: "aggregate.py, list_tags.py, link_feedback.py and resolve_feedback.py now read their install's declared feedback sink when run from a copy, as in every workspace made by the workspace maker, using the same copy rule as the writers (INF-500d-4-xiv)."
description: "feedback_sink.py gains reader_root and ambiguity, both built on the existing is_copy, config_dir_for and ambiguity refusal; feedback_reader.resolve takes the copy root; the four readers derive their root through reader_root instead of following links. Linked layouts and runs from the install keep today's root and refusal text. Tests: unit_tests/feedback/test_inf_500d_4_xiv_copied_readers.py."
commits:
breaking: false
---

## Entry

The feedback writers were fixed earlier today to work from the copies a workspace holds. The
tools that read and update the collected feedback had the same problem: run from a workspace,
they refused because they looked for their settings next to the copy. They now find the
install's settings the same way the writers do, and behave as before everywhere else.
