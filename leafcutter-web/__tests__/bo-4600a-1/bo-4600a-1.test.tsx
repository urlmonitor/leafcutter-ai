/**
 * BO-4600a-1 - the Atlas run screen lists every run of the project with its
 * route, state and waiting question, exactly as the run list gives them.
 * covers: BO-4600a-1
 */
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StubInstall } from "../helpers/stub-run-command";
import {
  FOUR_IDS,
  FOUR_RUNS,
  STATES,
  WAITING_ID,
  dropStub,
  hasToken,
  isReadCall,
  loadRunsModule,
  renderRunsPage,
  rowOf,
  runLinks,
  serve,
  serveFour,
  textOf,
  useStub,
  waitingStatus,
} from "./run-screen";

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
  stub = useStub();
});
afterEach(() => dropStub(stub));

function expectFourRows(container: HTMLElement) {
  expect(runLinks(container).sort()).toEqual(FOUR_IDS.map((id) => `/runs/${id}`).sort());
  for (const run of FOUR_RUNS) {
    const row = rowOf(container, run.run_id);
    expect(row.querySelector(`a[href="/runs/${run.run_id}"]`), `${run.run_id} links to its page`).not.toBeNull();
    const text = textOf(row);
    expect(text).toContain(run.run_id);
    expect(hasToken(text, run.route), `${run.run_id} route ${run.route} in: ${text}`).toBe(true);
    expect(hasToken(text, run.status), `${run.run_id} state ${run.status} in: ${text}`).toBe(true);
    for (const other of STATES.filter((s) => s !== run.status)) {
      expect(hasToken(text, other), `${run.run_id} must not also read ${other}`).toBe(false);
    }
  }
}

describe("run list screen", () => {
  it("test_run_screen_shows_exactly_the_four_runs_with_route_and_state_as_listed", async () => {
    // covers: BO-4600a-1
    // angle: criterion
    serveFour(stub);
    const { container } = await renderRunsPage();
    expectFourRows(container);
  });

  it("test_waiting_run_shows_its_waiting_step_and_that_a_question_waits", async () => {
    // covers: BO-4600a-1
    // angle: criterion
    serveFour(stub);
    let view = await renderRunsPage();
    const text = textOf(rowOf(view.container, WAITING_ID));
    expect(hasToken(text, "gate-ba"), text).toBe(true);
    expect(text).toMatch(/question/i);
    expect(text).toMatch(/\b(person|you)\b/i);
    for (const id of FOUR_IDS.filter((i) => i !== WAITING_ID)) {
      expect(textOf(rowOf(view.container, id)), id).not.toMatch(/question/i);
    }
    expect(stub.calls()).toContainEqual(["status", WAITING_ID]);

    // Step and question come from the status answer, not from the state: the
    // list is unchanged, the status names another step and no pending question.
    cleanup();
    stub.reply(["status", WAITING_ID], { stdout: waitingStatus(FOUR_RUNS[1], "design-tests", false) });
    view = await renderRunsPage();
    const later = textOf(rowOf(view.container, WAITING_ID));
    expect(hasToken(later, "design-tests"), later).toBe(true);
    expect(hasToken(later, "gate-ba"), later).toBe(false);
    expect(later).not.toMatch(/question/i);
  });

  it("test_runs_and_states_shown_equal_the_run_commands_list_for_the_same_project", async () => {
    // covers: BO-4600a-1
    // angle: criterion
    const runs = [
      ...FOUR_RUNS,
      // a seventh label the screen has no reason to know
      { run_id: "pf-20261025-5e7a", route: "plan_feature", status: "paused_for_audit", markers: [], reason: null },
    ];
    serve(stub, runs as any);
    const direct = spawnSync(process.execPath, [path.join(stub.root, ".leafcutter", "bin", "stub.cjs"), "list"], {
      encoding: "utf8",
    });
    const listed = JSON.parse(direct.stdout).runs as Array<{ run_id: string; status: string }>;
    expect(listed).toHaveLength(5);

    const { getRuns } = await loadRunsModule();
    expect(typeof getRuns, "lib/data/runs.ts exports getRuns()").toBe("function");
    const loaded = JSON.stringify(await getRuns());
    for (const run of listed) {
      expect(loaded).toContain(run.run_id);
      expect(loaded).toContain(`"${run.status}"`);
    }

    const { container } = await renderRunsPage();
    expect(runLinks(container).sort()).toEqual(listed.map((r) => `/runs/${r.run_id}`).sort());
    for (const run of listed) {
      const text = textOf(rowOf(container, run.run_id));
      expect(hasToken(text, run.status), `${run.run_id} reads ${run.status}: ${text}`).toBe(true);
    }
  });

  it("test_opening_and_refreshing_the_screen_leaves_every_run_file_unchanged", async () => {
    // covers: BO-4600a-1
    // angle: real_artifact
    const runRoot = path.join(stub.root, ".leafcutter", "logs", "runs");
    const old = new Date("2026-10-25T12:00:00Z");
    for (const run of FOUR_RUNS) {
      for (const file of ["run.json", "events.jsonl", path.join("interactions", "int-1.json")]) {
        const full = path.join(runRoot, run.run_id, file);
        fs.mkdirSync(path.dirname(full), { recursive: true });
        fs.writeFileSync(full, JSON.stringify(run) + "\n");
        fs.utimesSync(full, old, old);
      }
    }
    // Everything in the install except the stub's own bookkeeping.
    const snapshot = (dir = stub.root): string[] =>
      fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
        const full = path.join(dir, e.name);
        const name = path.relative(stub.root, full).split(path.sep).join("/");
        if (name === ".leafcutter/bin") return [];
        if (e.isDirectory()) return [`${name}/`, ...snapshot(full)];
        return [`${name} ${fs.statSync(full).mtimeMs} ${fs.readFileSync(full).toString("base64")}`];
      }).sort();
    serveFour(stub);
    const before = snapshot();

    await renderRunsPage();
    cleanup();
    const { container } = await renderRunsPage();
    expectFourRows(container);

    expect(snapshot()).toEqual(before);
    expect(snapshot().some((line) => line.includes("checkpoints.sqlite"))).toBe(false);
    const calls = stub.calls();
    expect(calls.filter((c) => c[0] === "list").length, "each opening reads the list anew").toBeGreaterThanOrEqual(2);
    expect(calls.filter((c) => !isReadCall(c))).toEqual([]);
  });

  it("test_run_screen_page_is_reachable_and_lists_runs_through_the_run_command", async () => {
    // covers: BO-4600a-1
    // angle: reachability
    serveFour(stub);
    const { container } = await renderRunsPage();
    expect(stub.calls()).toContainEqual(["list"]);
    expect(stub.calls().filter((c) => !isReadCall(c))).toEqual([]);
    for (const id of FOUR_IDS) expect(textOf(container)).toContain(id);
  });
});

describe("run list screen when a waiting run's status gives nothing to show", () => {
  // Each status answer exits 0 and parses; none of them says what this run waits for.
  const USELESS: Array<[string, unknown, RegExp]> = [
    ["another run", { ...waitingStatus(FOUR_RUNS[1]), run_id: "pf-20261025-ffff" }, /another run/i],
    [
      "unreadable",
      {
        run_id: WAITING_ID,
        status: null,
        markers: ["unreadable"],
        reason: { code: "unreadable", text: "events.jsonl ends half-way." },
        steps: [],
        pending_interactions: [],
      },
      /events\.jsonl ends half-way\./,
    ],
    ["no step, party or question", { run_id: WAITING_ID, status: "waiting_human", markers: [] }, /names no step/i],
  ];

  it.each(USELESS)("test_status_answer_with_%s_is_reported_as_a_problem", async (_label, stdout, cause) => {
    // covers: BO-4600a-1
    // angle: failure
    serveFour(stub);
    stub.reply(["status", WAITING_ID], { stdout });
    const { container } = await renderRunsPage();
    const text = textOf(rowOf(container, WAITING_ID));
    expect(text).toMatch(/could not be read/i);
    expect(text).toMatch(cause);
    expect(text, "nothing of another answer passes as this run's").not.toContain("gate-ba");
  });

  it("test_waiting_run_with_only_a_question_shows_it", async () => {
    // covers: BO-4600a-1
    // angle: failure
    serveFour(stub);
    stub.reply(["status", WAITING_ID], {
      stdout: { run_id: WAITING_ID, pending_interactions: [{ question: "Approve the drafted behaviours?" }] },
    });
    const { container } = await renderRunsPage();
    expect(textOf(rowOf(container, WAITING_ID))).toContain("Approve the drafted behaviours?");
  });

  it("test_waiting_run_whose_id_cannot_be_passed_on_says_so", async () => {
    // covers: BO-4600a-1
    // angle: failure
    const bad = "pf 1 & x";
    serve(stub, [{ run_id: bad, route: "plan_feature", status: "waiting_human", markers: [] }]);
    stub.reply(["list"], { stdout: { runs: [{ run_id: bad, route: "plan_feature", status: "waiting_human", markers: [] }] } });
    const { container } = await renderRunsPage();
    expect(textOf(rowOf(container, bad))).toMatch(/could not be read.*id/i);
    expect(stub.calls().filter((c) => c[0] === "status")).toEqual([]);
  });
});
