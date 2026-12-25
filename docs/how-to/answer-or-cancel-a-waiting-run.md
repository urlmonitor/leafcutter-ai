---
title: "How to answer or cancel a waiting run"
description: "Answer a run's question or cancel a waiting run from your own terminal with leafcutter answer, the way in for Atlas, what each refusal means and what this protection does not cover."
type: how-to
status: active
created: 2026-12-25
last_updated: 2026-12-25
components:
  - decision_kernel
related_docs:
  - docs/how-to/run-the-decision-kernel.md
  - docs/architecture/adrs/ADR-085-atlas-controls-runs.md
related_code:
  - kernel/graphs/answering/commands.py
  - kernel/graphs/answering/operations.py
  - kernel/interaction/channel_proof.py
---

# How to answer or cancel a waiting run

A run that asks a person waits until you answer. Atlas does not have to be running.

## Answer at your terminal

Run `leafcutter answer` in your own terminal. It lists every waiting question of the project with
its run id, then asks for a run id and your answer:

- a choice id, for example `approve`
- a choice id with a note: `approve -- priority: high`
- any other text, where the question allows free text
- `:cancel` to cancel the run. It asks once; only `y` or `yes` cancels.

Enter, `q`, end of input or Ctrl-C leave everything as it was. The text for you goes to stderr;
stdout carries one JSON object `{questions, answered, cancelled}`.

The command refuses before it asks anything when it runs inside an agent session
(`agent_session`) or its input is not a real terminal (`input_not_interactive`). In Git Bash's
own window on Windows the input is a pipe: use Windows Terminal, PowerShell or `winpty`.

Control characters in a question, except newline and tab, are shown as escapes. The recorded
text and the JSON are unchanged.

A decision run is listed but cannot be answered here yet. A run of `plan-feature` or
`build-feature` answers `route_unavailable` until its graph ships; nothing is recorded.

## The way in for Atlas

```
leafcutter submit <run-id> <interaction-id> <state-revision> --channel atlas --proof HEX
leafcutter cancel <run-id> --channel atlas --proof HEX
```

`submit` reads the answer object (`{"choice_id": ...}`, `{"free_text": ...}`) on stdin. The proof
is computed with the key of your user account; `kernel/interaction/channel_proof.py` documents the
exact form. Without a valid proof the call is refused as `channel_unverified`, and an answer
attempt is noted in the run's events. Exit code 0 means served, 2 refused with
`{"reason": {"code", "text"}}`.

The first recorded answer wins. A different second answer is refused as `not_pending` and names
the channel and time of the first; the identical answer again reports `replayed` and does nothing.

Only a run that waits can be cancelled. Cancelling deletes and commits no file.

## The key

The key is `leafcutter/answer.key` in your user configuration folder (Windows:
`AppData\Roaming` of your profile; macOS: `~/Library/Application Support`; Linux: `~/.config`).
It is created on first use, readable by you alone, and refused if that folder lies in the
project, a workspace or the run location. `HOME`, `APPDATA` and `XDG_CONFIG_HOME` do not move it.

## What this does not protect against

This stops mistakes and honest agents. It does not stop a hostile program running under the same
account: such a program can read the key, so it can make a proof (ADR-085 section 3.7).
