/**
 * BO-4600f-4 - the run screen keeps the run list's order, shows finished runs
 * in a section of their own and shows every field of a row as given.
 *
 * covers: BO-4600f-4
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import type { StubInstall } from "../helpers/stub-run-command";
import { STATES, hasToken, loadRunsModule, rowOf, runLinks } from "../bo-4600a-1/run-screen";
import { endInstall, newInstall, openRunScreen, textOf, type Json } from "../bo-4600g-3/support";
import {
  BROKEN,
  BUILDING,
  DELIVERED,
  FINALIZE,
  FINISHED,
  HOSTED,
  HUB,
  OLD,
  RESTARTABLE,
  UNFINISHED,
  entries,
  entry,
  serveReal,
} from "./real-runs";

vi.mock("server-only", () => ({}));
vi.mock("next/navigation", () => ({
  notFound: vi.fn(),
  redirect: vi.fn(),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/runs",
  useSearchParams: () => new URLSearchParams(),
}));

let stub: StubInstall;
beforeEach(() => {
  stub = newInstall();
});
afterEach(() => endInstall(stub));

const hrefs = (ids: string[]) => ids.map((id) => `/runs/${id}`);

/** Row text without the texts the run itself carries. */
function own(container: ParentNode, run: Json): string {
  let text = textOf(rowOf(container, run.run_id));
  for (const given of [run.reason?.text, run.waiting_for, run.name, run.branch]) {
    if (given) text = text.split(given).join(" ");
  }
  return text;
}

const steps = (done: number, total: number) => new RegExp(`\\b${done}\\s*(of|/)\\s*${total}\\s*steps\\b`, "i");
const priority = (word: string) => new RegExp(`\\bpriority\\b\\W{0,4}${word}\\b`, "i");

describe("BO-4600f-4: the run screen", () => {
  it("test_unfinished_runs_keep_the_answers_order_and_finished_follow", async () => {
    // covers: BO-4600f-4
    // angle: criterion
    serveReal(stub);
    const { container } = await openRunScreen();
    expect(runLinks(container), "the answer's order, nothing sorted or grouped again").toEqual(hrefs(DELIVERED));
    const finished = screen.getByRole("region", { name: /^finished\b/i });
    expect(runLinks(finished), "completed, cancelled and the ended failed run").toEqual(hrefs(FINISHED));
    for (const id of [...UNFINISHED, BROKEN]) expect(finished.contains(rowOf(container, id)), id).toBe(false);
  });

  it("test_each_row_shows_every_field_as_the_answer_gives_it", async () => {
    // covers: BO-4600f-4
    // angle: criterion
    const runs = entries();
    const building = runs.find((r) => r.run_id === BUILDING)!;
    building.progress = { done: 7, total: 3, unit: "steps" }; // unusual: must not be recomputed
    serveReal(stub, runs);
    const { container } = await openRunScreen();

    const expected: Array<[string, number, number, string]> = [
      [HUB, 4, 19, "medium"],
      [RESTARTABLE, 7, 21, "critical"],
      [HOSTED, 5, 15, "none"],
      [BUILDING, 7, 3, "high"],
      [FINALIZE, 8, 8, "none"],
    ];
    for (const [id, done, total, level] of expected) {
      const run = runs.find((r) => r.run_id === id)!;
      const text = textOf(rowOf(container, id));
      expect(text, `${id} name`).toContain(run.name);
      const rest = own(container, run);
      expect(hasToken(rest, run.status), `${id} state ${run.status} in: ${rest}`).toBe(true);
      for (const other of STATES.filter((s) => s !== run.status)) {
        expect(hasToken(rest, other), `${id} must not also read ${other}`).toBe(false);
      }
      expect(rest, `${id} progress`).toMatch(steps(done, total));
      expect(rest, `${id} priority`).toMatch(priority(level));
      if (run.waiting_for) expect(text, `${id} waiting line`).toContain(run.waiting_for);
      if (run.branch) expect(text, `${id} branch`).toContain(run.branch);
    }

    const build = own(container, building);
    expect(build).toMatch(/\bfastlane\b\W{0,4}ready\b/);
    expect(build).toMatch(/\bscratch\b\W{0,4}creating\b/);
    const final = own(container, entry(FINALIZE));
    expect(final).toMatch(/\bac\b\W{0,4}cleared\b/);
    expect(final).toMatch(/\bscratch\b\W{0,4}cleared\b/);
  });

  it("test_old_run_and_unreadable_run_show_no_invented_values", async () => {
    // covers: BO-4600f-4
    // angle: boundary
    serveReal(stub);
    const { container } = await openRunScreen();
    for (const id of [OLD, BROKEN]) {
      const row = rowOf(container, id);
      const text = textOf(row);
      expect(text, `${id}: the id is the name`).toContain(id);
      expect(text, id).not.toMatch(/\d+\s*(of|\/)\s*\d+|\bsteps?\b|\bACs\b/);
      expect(text, id).not.toMatch(/\b(null|undefined|NaN)\b/);
      expect(text, id).not.toMatch(priority("none"));
      expect(text, `${id}: priority is unknown, not missing`).toMatch(priority("unknown"));
      expect(row.querySelector('progress, [role="progressbar"]'), id).toBeNull();
    }
    expect(textOf(rowOf(container, BROKEN))).toContain(entry(BROKEN).reason.text);
  });

  it("test_loader_passes_order_and_values_through_unchanged", async () => {
    // covers: BO-4600f-4
    // angle: seam
    const runs = entries();
    const marked = runs.find((r) => r.run_id === HUB)!;
    marked.name = 'Plan: <b data-injected="1">bold</b>';
    serveReal(stub, runs);
    const { getRuns } = await loadRunsModule();
    const loaded = await getRuns();
    expect(loaded.ok).toBe(true);
    expect(loaded.runs.map((r: Json) => r.runId)).toEqual(DELIVERED);
    loaded.runs.forEach((run: Json, n: number) => {
      const given = runs[n];
      expect(run, given.run_id).toMatchObject({
        name: given.name,
        status: given.status,
        progress: given.progress,
        branch: given.branch,
        priority: given.priority,
        priorityStatus: given.priority_status,
        queuePosition: given.queue_position,
        listSection: given.list_section,
        failure: given.failure,
        failedLeafCount: given.failed_leaf_count,
        workspaces: given.workspaces.map((w: Json) => ({
          kind: w.kind,
          branch: w.branch,
          path: w.path,
          state: w.state,
          stateReason: w.state_reason,
        })),
      });
    });

    const { container } = await openRunScreen();
    expect(container.querySelector("[data-injected]"), "run text is never markup").toBeNull();
    expect(textOf(rowOf(container, HUB))).toContain(marked.name);
  });
});
