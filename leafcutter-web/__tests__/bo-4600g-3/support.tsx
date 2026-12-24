/**
 * Shared harness for the run-page tests (covers: BO-4600g-3, BO-4600g-3-i,
 * BO-4600g-3-iii). The run command is the stub install, reached through the
 * real process boundary; the real page, loader and components run.
 */
/// <reference types="vite/client" />
import React from "react";
import fs from "node:fs";
import path from "node:path";
import { cleanup, render } from "@testing-library/react";
import { vi } from "vitest";
import { createStubInstall, type StubInstall } from "../helpers/stub-run-command";

export type Json = Record<string, any>;

// A glob, not an import: while a page is missing each test fails on its own
// with the message below instead of the whole file failing to transform.
const PAGES = import.meta.glob("../../app/runs/**/page.tsx");

async function loadPage(key: string): Promise<(props?: any) => any> {
  const load = PAGES[`../../app/runs/${key}`];
  if (!load) throw new Error(`page missing: leafcutter-web/app/runs/${key}`);
  vi.resetModules(); // as a new tab: no module state from earlier renders
  return ((await load()) as { default: (props?: any) => any }).default;
}

export function newInstall(): StubInstall {
  const stub = createStubInstall();
  vi.stubEnv("LEAFCUTTER_REPO_ROOT", stub.root);
  return stub;
}

export function endInstall(stub: StubInstall) {
  cleanup();
  vi.unstubAllEnvs();
  stub.dispose();
}

export async function openRun(id: string) {
  cleanup();
  const Page = await loadPage("[...path]/page.tsx");
  return render(<>{await Page({ params: { path: [id] } })}</>);
}

export async function openRunScreen() {
  cleanup();
  const Page = await loadPage("page.tsx");
  return render(<>{await Page({ params: {}, searchParams: {} })}</>);
}

/** The list answer plus one status answer per run. */
export function serve(stub: StubInstall, statuses: Json[]) {
  stub.reply(["list"], { stdout: { runs: statuses.map(listEntry) } });
  for (const s of statuses) stub.reply(["status", s.run_id], { stdout: s });
}

/** A refusal of the status call. No record fixes its reason code. */
export function refuse(stub: StubInstall, id: string) {
  stub.reply(["status", id], {
    stdout: { reason: { code: "stub_refusal", text: `The run command refused ${id}.` } },
    exitCode: 2,
  });
}

const STATUS_ONLY = ["steps", "pending_interactions", "where_to_answer", "history", "current_step_id", "last_status_change"];

export function listEntry(status: Json): Json {
  return Object.fromEntries(Object.entries(status).filter(([k]) => !STATUS_ONLY.includes(k)));
}

const MOCK_DATA = path.resolve(__dirname, "../../../docs/product-truth/mock-data/leafcutter/work-hub.mock.json");

export function record(id: string): Json {
  const all = JSON.parse(fs.readFileSync(MOCK_DATA, "utf8")).entities.WorkflowRun.records as Json[];
  const found = all.find((r) => r.id === id);
  if (!found) throw new Error(`no mock record ${id}`);
  return found;
}

/**
 * A step run's status in the shape of BO-4600f-1, f-3 and g-2, from the mock
 * record. The Stage 3 marker 'archived' and its field are left out.
 */
export function stepRun(id: string): Json {
  const r = record(id);
  return {
    run_id: r.id,
    name: r.name,
    run_kind: r.run_kind,
    route: r.route,
    status: r.status,
    markers: [],
    waiting_for: r.waiting_for,
    waiting_on: null,
    started_at: r.started_at,
    last_change_at: "2026-12-22T08:44:44Z",
    reason: null,
    progress: r.progress,
    current_step_id: r.current_step_id,
    steps: (r.steps as Json[]).map((s) => ({
      id: s.id,
      label: s.label,
      actor_kind: s.actor_kind,
      status: s.status,
      is_subgraph: s.is_subgraph,
      level_id: null,
    })),
    branch: r.branch,
    workspaces: (r.workspaces as Json[]).map((w) => ({ ...w, state_reason: null })),
    last_status_change: { channel: null, ...r.last_status_change },
  };
}

export const FINALIZE = "fin-atlas-localhost-bind-20261222";
export const PLANNING = "human-work-hub-20261222";
export const WAITING = "run-3e91d07a5c2b48f1";
export const COMPLETED = "run-bcb0b6ce3bd04c6b";
export const FAILED = "run-5cc62ea8ec0d40c4";

export const QUESTION_LINES = [
  "How long should finished runs stay on disk?",
  "Keep them <30 days>, 90 days or forever.",
  "The choice applies to every run folder.",
];
export const QUESTION = `${QUESTION_LINES[0]}\n\n${QUESTION_LINES[1]}\n${QUESTION_LINES[2]}`;

export function entry(kind: string, text: string, at: string, extra: Json = {}): Json {
  return { at, kind, text, interaction_id: null, work: null, ...extra };
}

export const WAITING_HISTORY = [
  entry("started", "Started", "2026-12-23T08:00:11Z"),
  entry("work_asked", "Research asked for", "2026-12-23T08:00:20Z", { work: "evidence_summary" }),
  entry("work_received", "Research received", "2026-12-23T08:02:05Z", { work: "evidence_summary" }),
  entry("question_asked", "Question asked", "2026-12-23T08:04:52Z", { interaction_id: "question-3e91-1" }),
];

/** A decision run's status with exactly the DK-900e-2-iv keys. */
function decisionRun(id: string, over: Json): Json {
  return {
    run_id: id,
    name: record(id).name,
    run_kind: "decision",
    status: "completed",
    markers: [],
    waiting_for: null,
    waiting_on: null,
    started_at: "2026-12-23T08:00:11Z",
    last_change_at: "2026-12-23T08:09:30Z",
    reason: null,
    steps: null,
    pending_interactions: [],
    where_to_answer: null,
    history: [],
    ...over,
  };
}

export function waitingRun(over: Json = {}): Json {
  return decisionRun(WAITING, {
    status: "waiting_human",
    waiting_for: `the person: ${QUESTION_LINES[0]}`,
    waiting_on: {
      party: "person",
      party_text: "the person",
      interaction_id: "question-3e91-1",
      work: null,
      work_text: null,
      question_line: QUESTION_LINES[0],
    },
    pending_interactions: [
      {
        interaction_id: "question-3e91-1",
        party: "person",
        party_text: "the person",
        work: null,
        work_text: null,
        question: QUESTION,
        asked_at: "2026-12-23T08:04:52Z",
      },
    ],
    where_to_answer: {
      terminal: null,
      atlas: null,
      reason: { code: "no_terminal_answer_command", text: "This install has no terminal answer command." },
    },
    history: WAITING_HISTORY,
    ...over,
  });
}

export const COMPLETED_HISTORY = [
  entry("started", "Started", "2026-12-23T08:00:11Z"),
  entry("question_asked", "Question asked", "2026-12-23T08:03:00Z", { interaction_id: "question-bcb0-1" }),
  entry("question_answered", "Question answered", "2026-12-23T08:05:00Z", { interaction_id: "question-bcb0-1" }),
  entry("ended", "Completed", "2026-12-23T08:09:30Z"),
];

export function completedRun(over: Json = {}): Json {
  return decisionRun(COMPLETED, { history: COMPLETED_HISTORY, ...over });
}

export const FAILED_REASON = "Nothing available could take the request on.";
export const FAILED_HISTORY = [
  entry("started", "Started", "2026-12-23T08:00:11Z"),
  entry("ended", "Failed", "2026-12-23T08:01:47Z"),
];

export function failedRun(over: Json = {}): Json {
  return decisionRun(FAILED, {
    status: "failed",
    reason: { code: "unsupported", text: FAILED_REASON },
    history: FAILED_HISTORY,
    ...over,
  });
}

/** All text below an element, text nodes separated so words stay apart. */
export function textOf(el: Node): string {
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  const parts: string[] = [];
  for (let n = walker.nextNode(); n; n = walker.nextNode()) parts.push(n.textContent ?? "");
  return parts.join(" ").replace(/\s+/g, " ").trim();
}

export const pageText = () => textOf(document.body);

const ITEMS = 'li, tr, [role="listitem"], [role="row"]';

/** The one list item or table row that holds this text. */
export function itemWith(text: string): HTMLElement {
  const holding = Array.from(document.body.querySelectorAll<HTMLElement>(ITEMS)).filter((e) =>
    (e.textContent ?? "").includes(text),
  );
  const innermost = holding.filter((e) => !holding.some((o) => o !== e && e.contains(o)));
  if (innermost.length !== 1) {
    throw new Error(`expected one list item or table row with "${text}", found ${innermost.length}`);
  }
  return innermost[0];
}
