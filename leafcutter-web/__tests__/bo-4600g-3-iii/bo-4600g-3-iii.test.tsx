/**
 * An opened decision run: its recorded entries in order instead of a step list,
 * its open question in full, and no way to answer where none exists.
 *
 * covers: BO-4600g-3-iii
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import type { StubInstall } from "../helpers/stub-run-command";
import {
  COMPLETED,
  COMPLETED_HISTORY,
  FAILED,
  FAILED_HISTORY,
  FAILED_REASON,
  QUESTION,
  QUESTION_LINES,
  WAITING,
  WAITING_HISTORY,
  completedRun,
  endInstall,
  entry,
  failedRun,
  newInstall,
  openRun,
  pageText,
  serve,
  textOf,
  waitingRun,
  type Json,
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

async function open(run: Json) {
  serve(stub, [run]);
  await openRun(run.run_id);
}

const historyList = () => screen.getByRole("list", { name: "History" });

/** The History list shows exactly these entries, in this order, each with its time. */
function expectHistory(expected: Json[]) {
  const items = within(historyList()).getAllByRole("listitem");
  expect(items).toHaveLength(expected.length);
  expected.forEach((e, n) => {
    expect(textOf(items[n])).toContain(e.text);
    expect(items[n].querySelector("time")?.getAttribute("datetime")).toBe(e.at);
  });
}

/** What the page says outside the recorded entries. */
function outsideHistory(): string {
  const copy = document.body.cloneNode(true) as HTMLElement;
  copy.querySelectorAll('[aria-label="History"], ol, ul').forEach((l) => {
    if (l.textContent?.includes("Started")) l.remove();
  });
  return textOf(copy);
}

function expectNoStepView() {
  expect(pageText()).not.toMatch(/\d+\s*(of|\/)\s*\d+\s*steps?/i);
  for (const role of ["heading", "list", "region", "table"]) {
    expect(screen.queryByRole(role, { name: /steps/i }), `${role} about steps`).toBeNull();
  }
  expect(screen.queryByRole("progressbar")).toBeNull();
}

describe("BO-4600g-3-iii: an opened decision run", () => {
  it("test_waiting_decision_run_shows_its_four_entries_with_times_in_status_order", async () => {
    // covers: BO-4600g-3-iii
    await open(waitingRun());
    expectHistory(WAITING_HISTORY);

    const notAscending = [WAITING_HISTORY[0], WAITING_HISTORY[2], WAITING_HISTORY[1], WAITING_HISTORY[3]];
    await open(waitingRun({ history: notAscending }));
    expectHistory(notAscending);

    const twice = entry("other", "Research received", "2026-12-23T08:02:05Z");
    const doubled = [WAITING_HISTORY[0], twice, twice, WAITING_HISTORY[3]];
    await open(waitingRun({ history: doubled }));
    expectHistory(doubled);
  });

  it("test_decision_history_that_is_missing_or_unreadable_is_reported_unavailable", async () => {
    // covers: BO-4600g-3-iii
    const { history: _gone, ...absent } = waitingRun();
    for (const run of [absent, waitingRun({ history: [] }), waitingRun({ history: "Started" })]) {
      await open(run as Json);
      expect(pageText(), JSON.stringify((run as Json).history)).toMatch(
        /(recorded entries|history)[^.]{0,60}unavailable|unavailable[^.]{0,60}(recorded entries|history)/i,
      );
      expect(screen.queryByRole("list", { name: "History" })).toBeNull();
    }
  });

  it("test_waiting_decision_run_shows_its_full_question_as_where_it_is_now", async () => {
    // covers: BO-4600g-3-iii
    await open(waitingRun());
    const region = screen.getByRole("region", { name: "Open question" });
    expect(region.getAttribute("aria-current")).toBeTruthy();
    expect(region.getAttribute("aria-current")).not.toBe("false");
    for (const line of QUESTION_LINES) expect(region.textContent).toContain(line);

    const elements = Array.from(region.querySelectorAll<HTMLElement>("*"));
    const preserved = [region, ...elements].some(
      (e) =>
        (e.textContent ?? "").includes(QUESTION) &&
        [e, e.parentElement!].some(
          (x) => x.tagName === "PRE" || /pre-wrap|pre-line/.test(`${x.className} ${x.getAttribute("style") ?? ""}`),
        ),
    );
    const blockPerLine = QUESTION_LINES.every((line) =>
      elements.some((e) => /^(P|DIV|LI)$/.test(e.tagName) && e.textContent?.trim() === line),
    );
    expect(preserved || blockPerLine, "the line breaks of the question are kept").toBe(true);
    expect(outsideHistory()).toMatch(/wait\w*[^.?]{0,30}the person/i);
  });

  it("test_decision_question_offers_no_way_and_names_no_place_to_answer", async () => {
    // covers: BO-4600g-3-iii
    await open(waitingRun());
    screen.getByRole("region", { name: "Open question" }); // precondition
    for (const role of ["textbox", "radio", "checkbox", "combobox", "form"]) {
      expect(screen.queryAllByRole(role, { hidden: true }), role).toHaveLength(0);
    }
    expect(document.querySelector("form, input, textarea, select")).toBeNull();
    const name = /answer|submit|reply|send/i;
    expect(screen.queryAllByRole("button", { name, hidden: true })).toHaveLength(0);
    expect(screen.queryAllByRole("link", { name, hidden: true })).toHaveLength(0);
    expect(pageText()).not.toContain("leafcutter answer");
    expect(pageText()).not.toMatch(/answer (it )?(in Atlas|in (a|the) terminal|with)/i);
  });

  it("test_completed_decision_run_shows_history_to_its_end_and_no_open_question", async () => {
    // covers: BO-4600g-3-iii
    await open(completedRun());
    expectHistory(COMPLETED_HISTORY);
    expect(textOf(historyList()).match(/Completed/g)).toHaveLength(1);
    expect(screen.queryByRole("region", { name: "Open question" })).toBeNull();
    expect(pageText()).not.toMatch(/waits? for/i);

    const unended = COMPLETED_HISTORY.slice(0, 3);
    await open(completedRun({ history: unended }));
    expectHistory(unended);
    expect(textOf(historyList())).not.toContain("Completed");
  });

  it("test_failed_decision_run_shows_history_failed_state_and_reason", async () => {
    // covers: BO-4600g-3-iii
    for (const code of ["unsupported", null]) {
      await open(failedRun({ reason: { code, text: FAILED_REASON } }));
      expectHistory(FAILED_HISTORY);
      const outside = outsideHistory();
      expect(outside).toMatch(/\bfailed\b/i);
      expect(outside).toContain(FAILED_REASON);
      expect(outside).not.toContain("unsupported");
    }
  });

  it("test_opened_decision_runs_show_no_step_count_or_step_list", async () => {
    // covers: BO-4600g-3-iii
    const runs = [waitingRun(), completedRun(), failedRun(), waitingRun({ steps: [], progress: null })];
    for (const run of runs) {
      await open(run);
      expectHistory(run.history); // precondition
      expectNoStepView();
    }
  });

  it("test_decision_run_address_renders_its_history_through_the_real_page", async () => {
    // covers: BO-4600g-3-iii
    const runs = [waitingRun(), completedRun(), failedRun()];
    serve(stub, runs);
    for (const run of runs) {
      await openRun(run.run_id);
      expect(pageText()).toContain(run.name);
      expectHistory(run.history);
      const question = screen.queryByRole("region", { name: "Open question" });
      expect(question !== null, run.run_id).toBe(run.run_id === WAITING);
    }
    const calls = stub.calls();
    for (const id of [WAITING, COMPLETED, FAILED]) expect(calls).toContainEqual(["status", id]);
    for (const call of calls) expect(call).toEqual(call[0] === "list" ? ["list"] : ["status", call[1]]);
  });
});
