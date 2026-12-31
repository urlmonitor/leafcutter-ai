---
title: "No tracked file names a GitHub account for delivery"
date: "2026-12-31"
time: "16:00"
type: manual
components: 
  - build_orchestration
  - git_vcs_operations
summary: "Builds BO-4500c-5-vii. The two tests that required the pull-request agent's PROJECT_CONTEXT.md to name this repository's account and a gh auth switch command are gone. In their place, tests prove that the shared review step reads the account from an install's own untracked configuration key, that the shipped default configuration names no account and no repository, and that no git-tracked file sets the account key."
description: "tests/test_pull_request_project_context.py: removed test_emu_guard_urlmonitor_present and test_gh_auth_switch_instruction_present; kept test_title_length_limit_70_present and test_pr_summary_structure_present unchanged. Added: a scratch install whose untracked skills_config.json sets github_delivery.account to the stand-in octo-maintainer, with open_pr.py run against a recording stand-in gh (switch made; with the account removed from the github_delivery block, no switch); the real CLI run as a subprocess in that install; a step copy that drops the key read, which still opens the review but makes no switch; config/skills_config.default.json holding no github_delivery account or repository; the step's own configuration reader, loaded from the shared reference layout, finding no account or repository there; a git ls-files scan finding no tracked file that sets github_delivery.account; and a parse check that no context-file test asserts an account and that the two kept tests still assert the same strings. No production code changed: the step already reads the key and the shipped default already names no account. Maintainers set this repository's account in their own untracked install configuration, like any adopter. AC store: BO-4500c-5-vii done; BO-4500c-5 stays todo."
breaking: false
---

## Entry

The package no longer has a test that requires a tracked file to name this repository's own
GitHub account. Instead, tests prove that the shared review step takes the account from the
install's own untracked configuration, and that nothing the package ships names an account.
Every install, this repository's included, sets its own account in its own configuration.
