/**
 * Shared harness for the run list screen tests (BO-4600a-1 and its L3 records).
 * Not a test file. covers: BO-4600a-1, BO-4600a-1-i, BO-4600a-1-iii, BO-4600a-1-iv
 *
 * Nothing here names a component, prop or internal function of the screen: the
 * page is the default export of app/runs/page.tsx, a row is the row or list
 * item holding a run, and the run command is the stub of ../helpers.
 */
import path from "node:path";
import util from "node:util";
import { cleanup, render } from "@testing-library/react";
import { createStubInstall, type StubInstall } from "../helpers/stub-run-command";

// Imported by a computed path so that a missing screen fails each test by
// itself instead of failing the whole file while it is being transformed.
const PAGE = path.resolve(__dirname, "../../app/runs/page.tsx");
const LOADER = path.resolve(__dirname, "../../lib/data/runs.ts");

export async function renderRunsPage() {
  const mod = await import(/* @vite-ignore */ PAGE);
  const Page = mod.default as (props: unknown) => unknown;
  const ui = await Page({ params: {}, searchParams: {} });
  return render(ui as React.ReactElement);
}

export async function loadRunsModule(): Promise<Record<string, any>> {
  return import(/* @vite-ignore */ LOADER);
}

export function useStub(): StubInstall {
  const stub = createStubInstall();
  process.env.LEAFCUTTER_REPO_ROOT = stub.root;
  return stub;
}

export function dropStub(stub: StubInstall | undefined) {
  cleanup();
  delete process.env.LEAFCUTTER_REPO_ROOT;
  try {
    stub?.dispose();
  } catch {
    // a hanging stub process can hold the folder for a while on Windows
  }
}

/** Visible text with a space between elements, whitespace collapsed. */
export function textOf(el: Node): string {
  const parts: string[] = [];
  const visit = (n: Node) => {
    if (n.nodeType === 3) parts.push(n.textContent ?? "");
    else if (!["SCRIPT", "STYLE"].includes((n as Element).nodeName)) n.childNodes.forEach(visit);
  };
  visit(el);
  return parts.join(" ").replace(/\s+/g, " ").trim();
}

const ROW = 'tr, li, [role="row"], [role="listitem"]';

/** The innermost row or list item whose text or run link names this run. */
export function rowOf(root: ParentNode, id: string): HTMLElement {
  const rows = Array.from(root.querySelectorAll<HTMLElement>(ROW)).filter(
    (r) => textOf(r).includes(id) || r.querySelector(`a[href="/runs/${id}"]`),
  );
  const inner = rows.filter((r) => !rows.some((o) => o !== r && r.contains(o)));
  if (inner.length !== 1) throw new Error(`expected one row for ${id}, found ${inner.length}`);
  return inner[0];
}

export function runLinks(root: ParentNode): string[] {
  return Array.from(root.querySelectorAll('a[href^="/runs/"]')).map((a) => a.getAttribute("href")!);
}

/** True when `token` stands in `text` as a word of its own. */
export function hasToken(text: string, token: string): boolean {
  const escaped = token.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`(?<![\\w-])${escaped}(?![\\w-])`).test(text);
}

export const STATES = ["running", "waiting_human", "waiting_host", "completed", "failed", "cancelled"];

// ---- the four planning/build runs of BO-4600a-1 ---------------------------

export interface PlanningRun {
  run_id: string;
  route: string;
  status: string;
  markers: string[];
  reason: { code: string | null; text: string } | null;
}

export const FOUR_RUNS: PlanningRun[] = [
  { run_id: "pf-20261025-7c1e", route: "plan_feature", status: "completed", markers: [], reason: null },
  { run_id: "pf-20261025-b402", route: "plan_feature", status: "waiting_human", markers: [], reason: null },
  { run_id: "pf-20261025-e9a3", route: "plan_feature", status: "cancelled", markers: [], reason: null },
  {
    run_id: "gr-build-0311",
    route: "build",
    status: "failed",
    markers: [],
    reason: { code: "red_gate", text: "The red gate failed twice." },
  },
];
export const FOUR_IDS = FOUR_RUNS.map((r) => r.run_id);
export const WAITING_ID = "pf-20261025-b402";

export function statusOf(entry: Record<string, unknown>, extra: Record<string, unknown> = {}) {
  return { ...entry, steps: [], pending_interactions: [], where_to_answer: null, ...extra };
}

export function waitingStatus(entry: PlanningRun, step = "gate-ba", pending = true) {
  return statusOf(entry as unknown as Record<string, unknown>, {
    steps: [
      { step: "triage-request", outcome: "passed" },
      { step: "author-ba", outcome: "passed" },
      { step, outcome: "waiting" },
    ],
    waiting_step: step,
    pending_interactions: pending
      ? [
          {
            interaction_id: "int-b402-1",
            party: "person",
            party_text: "the person",
            work: null,
            work_text: null,
            question: "Approve the drafted behaviours?",
            asked_at: "2026-10-25T10:41:02Z",
          },
        ]
      : [],
    where_to_answer: {
      terminal: null,
      atlas: null,
      reason: { code: "no_terminal_answer_command", text: "This install has no terminal answer command." },
    },
  });
}

/** `list` answers `runs`; `status <id>` answers for every readable entry. */
export function serve(stub: StubInstall, runs: Array<Record<string, any>>) {
  stub.reply(["list"], { stdout: { runs } });
  for (const r of runs) {
    if (r.markers?.includes("unreadable")) continue;
    stub.reply(["status", r.run_id], {
      stdout: r.run_id === WAITING_ID ? waitingStatus(r as PlanningRun) : statusOf(r),
    });
  }
}

export function serveFour(stub: StubInstall) {
  serve(stub, FOUR_RUNS as unknown as Array<Record<string, any>>);
}

/** Only `["list"]` and `["status", <run-id>]` may ever be asked of the command. */
export function isReadCall(args: string[]): boolean {
  return (args.length === 1 && args[0] === "list") || (args.length === 2 && args[0] === "status");
}

// ---- process spy: the real child_process, with every start recorded --------

export interface Spawned {
  fn: string;
  args: unknown[];
}

export function spyChildProcess(actual: any, log: Spawned[]) {
  const wrapped: any = { ...actual };
  for (const fn of ["spawn", "spawnSync", "execFile", "execFileSync", "exec", "execSync", "fork"]) {
    const original = actual[fn];
    const spy: any = (...args: unknown[]) => {
      log.push({ fn, args });
      return original(...args);
    };
    const custom = original[util.promisify.custom];
    if (custom) {
      spy[util.promisify.custom] = (...args: unknown[]) => {
        log.push({ fn, args });
        return custom(...args);
      };
    }
    wrapped[fn] = spy;
  }
  wrapped.default = wrapped;
  return wrapped;
}

export function expectNoShell(log: Spawned[]) {
  if (log.length === 0) throw new Error("no process was started");
  for (const { fn, args } of log) {
    if (fn === "exec" || fn === "execSync") throw new Error(`${fn} always runs a shell`);
    for (const a of args) {
      if (a && typeof a === "object" && !Array.isArray(a) && (a as { shell?: unknown }).shell) {
        throw new Error(`${fn} was given the shell option`);
      }
    }
  }
}
