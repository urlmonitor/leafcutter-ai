---
title: "The rule that keeps test-defect names out of must_catch now has tests and an eval, and its requirement is closed"
date: "2026-12-15"
time: "09:11"
type: manual
components:
  - testing_quality
  - ac_store
summary: "TQ-500f-2-iii (the test designer leaves a wrong-version name that describes a defect in a test out of must_catch, and the preparer answers such a name could_not_prepare with fixed wording) was implemented in be35fa963 but stayed todo with no proof. It is a prompt record, so ADR-076 A2.1 rules out a verified_by reason; it is now proved by seven covers-tagged prompt tests (the rule paragraph and its bullets, the preparer's fixed reason and Read-only tools, and the real render CLI for both agents) and by a new local-only label-mode eval case, test-designer-test-defect, whose first row is the requirement's Given. The eval met its threshold in both live runs. A second entry runs the same rows on the template with only this rule removed; it scored the same on the test-defect names, so on these rows the eval shows the behaviour holds, not that the paragraph causes it. TQ-500f-2-iii, its parent TQ-500f-2 (all three children now done) and ticket 01 of the wrong-version pinning epic are marked done; all eight tickets of that epic are now done."
description: "New: unit_tests/ac_driven_dev/test_designer_prompt/test_tq_500f_2_iii.py, scripts/evals/sets/test-designer-test-defect.jsonl, scripts/evals/fixtures/test-designer.before-tq-500f-2-iii.md, two local_only entries in scripts/evals/agent_eval_config.json (local only like the test-designer entry, so a change to test-designer.md demands no CI eval result); the agent lists in unit_tests/evals/test_agent_eval_config_triggers.py and the sets listing in unit_tests/evals/tq200d4/test_tq200d4_no_test_collected.py name the new entries and set. Record changes: TQ-500f-2-iii gains test_spec, covered_by, implemented_by and notes recording the measured limit, and is marked done through mark_ac_done.py with the coverage gate; TQ-500f-2 marked done the same way."
commits:
breaking: false
---

## Entry

The rule that keeps a test's own defects out of the list of wrong versions a drive must
prepare is now checked by tests and by a model evaluation, and its requirement is closed.
The evaluation shows the test designer keeps those names out; it also showed the model does
so even without the rule's paragraph on these examples, which is recorded on the
requirement.
