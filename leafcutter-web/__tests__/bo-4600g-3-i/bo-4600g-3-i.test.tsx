/**
 * An address of a run that is not in the run list says so by name, a run
 * without a workspace says it has none, and an unreadable list is not "no run".
 *
 * covers: BO-4600g-3-i
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import type { StubInstall } from "../helpers/stub-run-command";
import {
  FINALIZE,
  WAITING,
  WAITING_HISTORY,
  endInstall,
  listEntry,
  newInstall,
  openRun,
  pageText,
  refuse,
  serve,
  stepRun,
  textOf,
  waitingRun,
} from "../bo-4600g-3/support";

vi.mock("server-only", () => ({}));
vi.mock("next/headers", () => ({ headers: () => new Headers(), cookies: () => ({ get: () => undefined }) }));
vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("NEXT_NOT_FOUND");
  },
  redirect: vi.fn(),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn(), refresh: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/runs",
  useSearchParams: () => new URLSearchParams(),
}));

let stub: StubInstall;
beforeEach(() => {
  stub = newInstall();
});
afterEach(() => endInstall(stub));

const GONE = "pf-20260101-gone";
const NOT_FOUND = `No run ${GONE} in this project`;
const LIST_UNAVAILABLE = /run list[^.]{0,40}unavailable|unavailable[^.]{0,40}run list/i;
const WITHOUT_WORKSPACE = /without (a )?workspace|no workspace/i;

/** A readable list that does not hold the run, and a refused status call. */
function serveGone() {
  serve(stub, [stepRun(FINALIZE)]);
  refuse(stub, GONE);
}

function expectNotFound() {
  expect(pageText()).toContain(NOT_FOUND);
  const toRunScreen = screen.getAllByRole("link").filter((a) => a.getAttribute("href") === "/runs");
  expect(toRunScreen, "a link to the run screen").not.toHaveLength(0);
}

describe("BO-4600g-3-i: an unknown run, and a run without a workspace", () => {
  it("test_run_without_workspace_says_it_has_none", async () => {
    // covers: BO-4600g-3-i
    const history = [WAITING_HISTORY[0], WAITING_HISTORY[3]];
    serve(stub, [{ ...waitingRun({ history }), workspaces: [], branch: null }, stepRun(FINALIZE)]);
    await openRun(WAITING);
    const items = within(screen.getByRole("list", { name: "History" })).getAllByRole("listitem");
    expect(items.map((i) => textOf(i))).toEqual([
      expect.stringContaining("Started"),
      expect.stringContaining("Question asked"),
    ]);
    expect(pageText()).toMatch(WITHOUT_WORKSPACE);
    // the question has words of its own ("run folder"), so it is left out
    const rest = document.body.cloneNode(true) as HTMLElement;
    rest.querySelectorAll('[aria-label="Open question"]').forEach((e) => e.remove());
    expect(textOf(rest), "no workspace line with empty values").not.toMatch(/\b(branch|folder|null|undefined)\b/i);

    await openRun(FINALIZE); // control: a run with workspaces does not say it has none
    expect(pageText()).not.toMatch(WITHOUT_WORKSPACE);
  });

  it("test_unknown_run_address_is_named_with_a_link_to_the_run_screen", async () => {
    // covers: BO-4600g-3-i
    serveGone();
    await openRun(GONE);
    expectNotFound();
    expect(pageText()).not.toMatch(/unavailable/i);
  });

  it("test_unreadable_list_is_never_reported_as_run_not_found", async () => {
    // covers: BO-4600g-3-i
    // read, without the id
    serveGone();
    await openRun(GONE);
    expectNotFound();

    // read, with the id
    const run = stepRun(FINALIZE);
    serve(stub, [run]);
    await openRun(FINALIZE);
    expect(pageText()).toContain(run.name);
    expect(pageText()).not.toContain("No run ");

    // read, with the id, but the status call is refused
    refuse(stub, FINALIZE);
    await openRun(FINALIZE);
    expect(pageText()).not.toContain("No run ");
    expect(pageText()).toMatch(/unavailable/i);

    const unreadable = [
      { stdout: "", exitCode: 1, stderr: "boom" },
      { stdout: { runs: [listEntry(run)] }, exitCode: 1 },
      { stdout: '{"runs": [{"run_id": "fin-atl' },
      { stdout: { runs: null } },
    ];
    refuse(stub, GONE);
    for (const reply of unreadable) {
      stub.reply(["list"], reply);
      await openRun(GONE);
      expect(pageText(), JSON.stringify(reply)).toMatch(LIST_UNAVAILABLE);
      expect(pageText(), JSON.stringify(reply)).not.toContain("No run ");
    }
  });

  it("test_unreadable_run_is_reported_unavailable_with_its_reason", async () => {
    // covers: BO-4600g-3-i
    const reason = "The run's records cannot be read: runs/" + FINALIZE + "/run.json";
    const broken = {
      run_id: FINALIZE,
      name: FINALIZE,
      status: null,
      markers: ["unreadable"],
      reason: { code: "unreadable", text: reason },
    };
    stub.reply(["list"], { stdout: { runs: [broken] } });
    stub.reply(["status", FINALIZE], { stdout: { ...broken, steps: [], history: null, pending_interactions: [] } });
    await openRun(FINALIZE);
    expect(pageText()).toMatch(/unavailable/i);
    expect(pageText()).toContain(reason);
    expect(pageText()).not.toContain("No run ");
    const { getRun } = await import("../../lib/data/runs");
    expect(await getRun(FINALIZE)).toEqual({ state: "run-unavailable", cause: reason });
  });

  it("test_address_page_answers_an_unknown_id_through_the_loader", async () => {
    // covers: BO-4600g-3-i
    serveGone();
    await openRun(GONE);
    expectNotFound();
    const calls = stub.calls();
    expect(calls, "the run list was really read").toContainEqual(["list"]);
    for (const call of calls) expect(call).toEqual(call[0] === "list" ? ["list"] : ["status", GONE]);
  });
});

describe("BO-4600g-3-i: workspaces that are given but cannot be read", () => {
  const UNAVAILABLE = /workspaces[^.]{0,60}unavailable|unavailable[^.]{0,60}workspaces/i;
  const good = stepRun(FINALIZE).workspaces[0];

  it.each([
    ["one malformed entry", [good, "feature/x"]],
    ["a non-list value", "none"],
    ["null", null],
  ])("test_workspaces_with_%s_are_reported_unavailable", async (_label, workspaces) => {
    // covers: BO-4600g-3-i
    serve(stub, [{ ...stepRun(FINALIZE), workspaces }]);
    await openRun(FINALIZE);
    expect(screen.getByRole("heading", { name: "Workspaces" })).toBeTruthy();
    expect(pageText()).toMatch(UNAVAILABLE);
    expect(pageText(), "no part of the list passes as the whole").not.toContain(good.branch);
    expect(pageText()).not.toMatch(WITHOUT_WORKSPACE);
  });

  it("test_status_without_a_workspaces_field_shows_no_workspace_section", async () => {
    // covers: BO-4600g-3-i
    const { workspaces: _gone, ...run } = stepRun(FINALIZE);
    serve(stub, [run]);
    await openRun(FINALIZE);
    expect(screen.queryByRole("heading", { name: "Workspaces" })).toBeNull();
  });
});
