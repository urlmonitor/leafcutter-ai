/**
 * The page of one run: steps in order, where it is now, workspaces, last
 * change, its own address, the way back, and no effect on the run.
 *
 * covers: BO-4600g-3
 */
import fs from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import { NextRequest } from "next/server";
import { middleware } from "@/middleware";
import type { StubInstall } from "../helpers/stub-run-command";
import {
  FINALIZE,
  PLANNING,
  endInstall,
  itemWith,
  newInstall,
  openRun,
  openRunScreen,
  pageText,
  serve,
  stepRun,
  textOf,
  type Json,
} from "./support";

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn(), refresh: vi.fn(), prefetch: vi.fn() }));

vi.mock("server-only", () => ({}));
vi.mock("next/headers", () => ({ headers: () => new Headers(), cookies: () => ({ get: () => undefined }) }));
vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("NEXT_NOT_FOUND");
  },
  redirect: vi.fn(),
  useRouter: () => router,
  usePathname: () => "/runs",
  useSearchParams: () => new URLSearchParams(),
}));

let stub: StubInstall;
beforeEach(() => {
  vi.clearAllMocks();
  stub = newInstall();
});
afterEach(() => endInstall(stub));

const ACTOR_WORDS: Record<string, RegExp> = {
  human: /\bperson\b/i,
  llm: /\b(model|AI agent)\b/i,
  jev: /\bJev\b/,
  deterministic: /\bcode\b/i,
};
const STATUS_WORDS: Record<string, RegExp> = { done: /\bdone\b/i, skipped: /\bskipped\b/i };

/** The mock record with one step run by Jev, so that all four actors occur. */
function finalizeRun(): Json {
  const run = stepRun(FINALIZE);
  run.steps.find((s: Json) => s.id === "postmerge").actor_kind = "jev";
  run.workspaces[1].branch = null;
  return run;
}

function expectSteps(run: Json) {
  const items = run.steps.map((s: Json) => itemWith(s.label));
  const parent = items[0].parentElement!;
  expect(items.every((i: HTMLElement) => i.parentElement === parent), "the steps form one list").toBe(true);
  expect(Array.from(parent.children), "the answer's steps, in the answer's order, none dropped").toEqual(items);
  run.steps.forEach((s: Json, n: number) => {
    const rest = textOf(items[n]).replace(s.label, " ");
    for (const [kind, words] of Object.entries(ACTOR_WORDS)) {
      expect(words.test(rest), `${s.id}: actor word for ${kind} in "${rest}"`).toBe(kind === s.actor_kind);
    }
    for (const [status, words] of Object.entries(STATUS_WORDS)) {
      expect(words.test(rest), `${s.id}: status ${status} in "${rest}"`).toBe(status === s.status);
    }
  });
}

function expectWorkspacesAndLastChange(run: Json) {
  const [ac, scratch] = run.workspaces;
  const first = itemWith(ac.path);
  const second = itemWith(scratch.path);
  expect(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  const acText = textOf(first);
  expect(acText).toContain(ac.branch);
  expect(acText.replace(ac.path, " ").replace(ac.branch, " ")).toMatch(/\bac\b/);
  expect(acText).toMatch(/\bcleared\b/i);
  const scratchText = textOf(second);
  expect(scratchText.replace(scratch.path, " ")).toMatch(/\bscratch\b/);
  expect(scratchText).toMatch(/\bcleared\b/i);
  expect(scratchText.replace(scratch.path, " "), "no branch is invented").not.toContain("scratch/");
  for (const t of [acText, scratchText]) expect(t).not.toMatch(/\b(null|undefined|unknown|reason)\b/i);

  const change = run.last_status_change;
  expect(pageText()).toMatch(/\brunner\b/i);
  expect(pageText()).toContain(change.why);
  const timed = document.querySelector(`time[datetime="${change.at}"]`);
  expect(Boolean(timed) || /2026-12-22[T ]08:36/.test(pageText()), "when the last change happened").toBe(true);
}

describe("BO-4600g-3: the page of one run", () => {
  it("test_finalize_run_detail_shows_steps_actors_workspaces_and_last_change", async () => {
    const run = finalizeRun();
    serve(stub, [run]);
    await openRun(FINALIZE);
    expect(pageText()).toContain(run.name);
    expect(run.steps).toHaveLength(8);
    expectSteps(run);
    expectWorkspacesAndLastChange(run);
  });

  it("test_workspace_without_a_state_shows_the_reason_not_cleared", async () => {
    const run = finalizeRun();
    run.workspaces[1] = { ...run.workspaces[1], state: null, state_reason: "workspace maker did not answer" };
    serve(stub, [run]);
    await openRun(FINALIZE);
    const unknown = textOf(itemWith(run.workspaces[1].path));
    expect(unknown).toMatch(/\bunknown\b/i);
    expect(unknown).toContain("workspace maker did not answer");
    expect(unknown).not.toMatch(/\bcleared\b/i);
    expect(textOf(itemWith(run.workspaces[0].path))).toMatch(/\bcleared\b/i); // control
  });

  it("test_waiting_run_marks_the_review_step_as_current", async () => {
    const marked = (s: Json) => {
      const item = itemWith(s.label);
      const current = [item, ...Array.from(item.querySelectorAll("[aria-current]"))].some((e) => {
        const value = e.getAttribute("aria-current");
        return value !== null && value !== "false";
      });
      return current || /\b(now|current|currently)\b/i.test(textOf(item).replace(s.label, " "));
    };
    const run = stepRun(PLANNING);
    serve(stub, [run]);
    await openRun(PLANNING);
    expect(run.steps.filter(marked).map((s: Json) => s.label)).toEqual(["Review the mock data"]);

    // control: the mark follows current_step_id, it is not derived from the step statuses
    serve(stub, [{ ...run, current_step_id: null }]);
    await openRun(PLANNING);
    expect(run.steps.filter(marked)).toEqual([]);
  });

  it("test_run_address_renders_the_same_run_without_earlier_clicks", async () => {
    const finalize = stepRun(FINALIZE);
    const planning = stepRun(PLANNING);
    serve(stub, [finalize, planning]);
    for (const [run, other] of [
      [finalize, planning],
      [planning, finalize],
    ]) {
      await openRun(run.run_id);
      expect(pageText()).toContain(run.name);
      expect(pageText()).not.toContain(other.name);
      itemWith(run.steps[0].label);

      const response = middleware(new NextRequest(`http://localhost/runs/${run.run_id}`));
      expect(response.headers.get("location"), "the address is not redirected").toBeNull();
      expect(response.status).toBe(200);
    }
  });

  it("test_closing_the_run_returns_to_the_run_screen", async () => {
    serve(stub, [stepRun(FINALIZE)]);
    await openRun(FINALIZE); // opened by address: there is no history to go back to
    const name = /\bclose\b|back to/i;
    const controls = [...screen.queryAllByRole("link", { name }), ...screen.queryAllByRole("button", { name })];
    expect(controls, "a close control").not.toHaveLength(0);
    const control = controls[0];
    expect(control.tabIndex, "keyboard reachable").toBeGreaterThanOrEqual(0);
    expect(control).not.toBeDisabled();
    if (control.tagName === "A") {
      expect(control.getAttribute("href")).toBe("/runs");
    } else {
      fireEvent.click(control);
      const targets = [...router.push.mock.calls, ...router.replace.mock.calls].map((c) => c[0]);
      expect(targets).toContain("/runs");
    }
  });

  it("test_opening_a_run_calls_only_read_commands", async () => {
    const runs = [stepRun(FINALIZE), stepRun(PLANNING)];
    serve(stub, runs);
    for (const run of runs) {
      const folder = path.join(stub.root, "debugging", "runs", run.run_id);
      fs.mkdirSync(folder, { recursive: true });
      fs.writeFileSync(path.join(folder, "run.json"), JSON.stringify(run));
    }
    const snapshot = () =>
      (fs.readdirSync(stub.root, { recursive: true }) as string[])
        .filter((f) => !f.endsWith("calls.jsonl")) // the stub's own record of calls
        .sort()
        .map((f) => {
          const stat = fs.statSync(path.join(stub.root, f));
          return stat.isFile() ? [f, fs.readFileSync(path.join(stub.root, f), "base64"), stat.mtimeMs] : [f];
        });
    const before = snapshot();
    const writers = ["writeFileSync", "appendFileSync", "writeFile", "appendFile", "createWriteStream",
      "mkdirSync", "mkdir", "rmSync", "rm", "unlinkSync", "unlink", "renameSync", "rename"] as const;
    const asyncWriters = ["writeFile", "appendFile", "mkdir", "rm", "unlink", "rename"] as const;
    const spies = [
      ...writers.map((w) => vi.spyOn(fs, w)),
      ...asyncWriters.map((w) => vi.spyOn(fs.promises, w)),
    ];
    try {
      for (const run of runs) await openRun(run.run_id);
      for (const spy of spies) expect(spy).not.toHaveBeenCalled();
    } finally {
      spies.forEach((s) => s.mockRestore());
    }
    expect(snapshot()).toEqual(before);

    const calls = stub.calls();
    for (const run of runs) expect(calls).toContainEqual(["status", run.run_id]);
    for (const call of calls) {
      expect(call[0] === "list" ? call : [call[0], call.length]).toEqual(call[0] === "list" ? ["list"] : ["status", 2]);
    }

    for (const bad of ["..", "../../etc/passwd", "..\\..\\x", "x;rm -rf .", "a&whoami", "a|b", "$(id)", "a b", "--help"]) {
      const count = stub.calls().length;
      try {
        await openRun(bad);
      } catch (error) {
        if ((error as Error).message !== "NEXT_NOT_FOUND") throw error;
      }
      expect(stub.calls().length, `"${bad}" is refused before any call`).toBe(count);
    }
  });

  it("test_row_link_opens_the_detail_page_of_that_run", async () => {
    const finalize = finalizeRun();
    const planning = stepRun(PLANNING);
    serve(stub, [finalize, planning]);
    for (const run of [finalize, planning]) {
      await openRunScreen();
      const link = screen.getAllByRole("link").find((a) => a.getAttribute("href") === `/runs/${run.run_id}`);
      expect(link, `the row of ${run.run_id} links to its address`).toBeTruthy();
      const [, , id] = link!.getAttribute("href")!.split("/");
      await openRun(id);
      expect(pageText()).toContain(run.name);
      if (run === finalize) {
        expectSteps(run);
        expectWorkspacesAndLastChange(run);
      } else {
        for (const s of run.steps) itemWith(s.label);
      }
    }
  });
});
