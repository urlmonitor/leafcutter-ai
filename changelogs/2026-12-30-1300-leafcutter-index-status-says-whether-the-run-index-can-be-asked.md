---
title: "leafcutter index-status says whether the run index can be asked"
date: "2026-12-30"
time: "13:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "New command leafcutter index-status: it answers unavailable with the reason when the derived run index in Neo4j is not configured or not reachable, never an empty result."
description: "DK-900e-2-iii. New module kernel.graphs.run_index.probe. The run list and the run status do not use the index."
breaking: false
---

## Entry

`leafcutter index-status` prints one object with `state`, `reason_code` and `reason`, and with `address` when one is configured. It never holds a run count or a run list. It exits 0 also when the index is unavailable.

The reason codes of `unavailable`:

- `disabled`: not configured. `knowledge.backend` is `none`, or the environment variable for the address is empty. Nothing is contacted.
- `unreachable`: no connection to the named address within one second, also when the name lookup hangs.
- `driver_missing`: something listens there, but the neo4j driver is not installed.
- `driver_failed`: something listens there, but the driver cannot use it, or it did not answer the driver within 0.6 seconds (`TimeoutError`). The reason names the kind of error only.
- `config_unreadable`: the kernel config cannot be used. The reason names the file.

The command reads the shipped kernel config and the override file named by `LEAFCUTTER_KERNEL_CONFIG`. A login written into the address and everything from `?` or `#` on are not printed.

When the server answers, the state is `available`. What the index then holds is not part of this change.
