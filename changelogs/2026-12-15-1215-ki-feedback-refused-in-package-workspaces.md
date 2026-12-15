---
title: "Known issue: feedback is refused in package workspaces"
date: "2026-12-15"
time: "12:15"
type: manual
components:
  - feedback_collector
summary: "Records an open high known issue: in workspaces made by the workspace maker, submit_feedback.py looks for the sink declaration in the wrong directory and refuses every phase-agent feedback record, while the pre-drive location query reports the sink as fine."
description: "New docs/known-issues/feedback-collector/open-high-ki-fc-20261215-workspace-copy-reads-repo-config.md. The feedback-collector index now lists both open issues; it said 'Open: 0' although KI-FC-20261116-it-po-in-no-allowed-writers was already open. No code changed."
commits:
breaking: false
---

## Entry

Phase agents working in a package workspace lose every feedback record. The command they
are told to run uses a copy of the feedback script that looks for its settings in the wrong
folder. It refuses each record, and the agent writes a failure marker in place of the record
id. The pre-drive check reads the right folder, so it reports the sink as fine.

Workspaces get copies on purpose, because a workspace must hold no links. The real defect is
that three scripts (feedback, telemetry and one hook) find their settings by assuming they were
reached through a link. This change only records the issue, with the evidence and a suggested fix. It also corrects
the feedback-collector index: it showed no open issues, although one was already open.
