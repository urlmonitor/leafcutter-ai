---
title: "ACs: Atlas can only be reached from your own machine"
date: "2026-12-22"
time: "13:00"
type: manual
components:
  - atlas_frontend
summary: "Approved acceptance criteria for binding Atlas to 127.0.0.1 and refusing every request whose Host is not 127.0.0.1:<port> or localhost:<port> (the DNS-rebinding defence of ADR-085 §4.1), plus the doc updates. ADR-085 §4.1 is amended to accept localhost. Requirements only; no behaviour change yet."
description: "Adds L1 UXP-490a under UXP-490 and UXP-1000, UXP-1001, UXP-1001-1, UXP-1001-2 and UXP-1002 (readiness approved, priority medium). Amends ADR-085 §4.1 and §3.5."
commits:
breaking: false
---

## Entry

Atlas (`leafcutter-web`, port 4319 by convention) currently runs `next dev` / `next start` with no
host pinned, so it listens on every interface. ADR-085 makes Atlas the place where runs are started and
answered, so it must be reachable only from the person's own machine. A web page they visit must not be
able to drive it through their browser either.

- **UXP-490a (L1).** Atlas can only be reached from your own machine.
- **UXP-1000.** The dev and start scripts pass `--hostname 127.0.0.1`. A request from another machine
  gets no answer, and the port given with `-p` keeps working.
- **UXP-1001.** Every request whose Host header is not exactly `127.0.0.1:<port>` or `localhost:<port>`
  gets one fixed 4xx before any route runs, `/_next/` included. Accepted requests behave as before.
  The check is a pure exported function that takes the started port, and it fails closed.
- **UXP-1001-1 / -1001-2.** Only the raw Host header decides; forwarding headers are ignored, and
  look-alikes such as `LOCALHOST:4319` and `127.1:4319` are refused. A refused request never sets the
  mock cookie.
- **UXP-1002.** The README, the atlas-frontend page, `components.json` and the glossary name
  http://127.0.0.1:4319, say localhost also works, and explain the bind and the Host check.

**ADR-085 amended.** §4.1 now accepts `localhost:<port>` as well as `127.0.0.1:<port>`. A DNS-rebinding page
always sends its own domain in Host, never `localhost`, so the defence holds and existing
http://localhost:4319 links keep working.
