/**
 * BO-4600a-1-iii - when the run list as a whole cannot be read, the run screen
 * says it is unavailable and never looks like there are no runs.
 * covers: BO-4600a-1-iii
 */
import fs from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StubInstall } from "../helpers/stub-run-command";
import {
  FOUR_IDS,
  FOUR_RUNS,
  dropStub,
  renderRunsPage,
  rowOf,
  runLinks,
  serveFour,
  textOf,
  useStub,
} from "../bo-4600a-1/run-screen";

const nav = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn(), revalidate: vi.fn() }));

vi.mock("server-only", () => ({}));
vi.mock("next/cache", () => ({
  revalidatePath: nav.revalidate,
  unstable_noStore: () => {},
  unstable_cache: (fn: unknown) => fn,
}));
vi.mock("next/navigation", () => ({
  notFound: vi.fn(),
  redirect: vi.fn(),
  useRouter: () => ({ push: nav.push, replace: nav.replace, refresh: nav.refresh }),
  usePathname: () => "/runs",
  useSearchParams: () => new URLSearchParams(),
}));

/** The screen's own wait for the run command must end well before this. */
const HANG_MS = 90_000;
const MUST_ANSWER_WITHIN_MS = 60_000;

let stub: StubInstall;
beforeEach(() => {
  vi.clearAllMocks();
  stub = useStub();
});
afterEach(() => {
  dropStub(stub);
  vi.unstubAllGlobals();
});

const wholeList = () => JSON.stringify({ runs: FOUR_RUNS }) + "\n";

const FAILURES: Record<string, () => void> = {
  // a full, parseable list on stdout: only the exit code says it failed
  "non-zero exit": () => stub.reply(["list"], { stdout: wholeList(), exitCode: 3, stderr: "run root not readable" }),
  "cut off half-way": () => stub.reply(["list"], { stdout: wholeList().slice(0, Math.floor(wholeList().length / 2)) }),
};

/** The run command answers, but far later than the screen may wait. */
function hang() {
  const late = JSON.stringify(wholeList());
  fs.writeFileSync(
    path.join(stub.root, ".leafcutter", "bin", "stub.cjs"),
    `setTimeout(() => process.stdout.write(${late}), ${HANG_MS});\n`,
  );
}

function tryAgainControl(): HTMLElement {
  const controls = [...screen.queryAllByRole("button"), ...screen.queryAllByRole("link")].filter((el) =>
    /try again/i.test(el.getAttribute("aria-label") ?? el.textContent ?? ""),
  );
  expect(controls, "one try-again control").toHaveLength(1);
  return controls[0];
}

function expectUnavailable(container: HTMLElement, label: string) {
  const text = textOf(container);
  expect(text, label).toContain("Run list unavailable");
  expect(text, label).toMatch(/not an empty list/i);
  const control = tryAgainControl();
  expect(control.tagName === "BUTTON" || control.tagName === "A" || control.tabIndex >= 0, label).toBe(true);
  expect(control.tabIndex, label).toBeGreaterThanOrEqual(0);
  expect((control as HTMLButtonElement).disabled ?? false, label).toBe(false);
}

function expectNothingAboutRuns(container: HTMLElement, label: string) {
  const text = textOf(container);
  for (const id of FOUR_IDS) expect(text, label).not.toContain(id);
  expect(runLinks(container).filter((h) => h !== "/runs/"), label).toEqual([]);
  expect(text, label).not.toMatch(/\bno runs\b/i);
  expect(text, label).not.toMatch(/\b\d+\s+runs?\b|\bruns?\s*[:(]\s*\d+/i);
}

describe("run list screen when the list cannot be read", () => {
  it("test_unreadable_list_says_unavailable_not_empty_and_offers_retry", async () => {
    // covers: BO-4600a-1-iii
    // angle: criterion
    for (const [label, fail] of Object.entries(FAILURES)) {
      fail();
      const { container } = await renderRunsPage();
      expectUnavailable(container, label);
      cleanup();
    }

    hang();
    const started = Date.now();
    const { container } = await renderRunsPage();
    expect(Date.now() - started, "the wait for the run command is bounded").toBeLessThan(MUST_ANSWER_WITHIN_MS);
    expectUnavailable(container, "timed out");
  });

  it("test_unreadable_list_shows_no_count_no_empty_message_and_no_stale_runs", async () => {
    // covers: BO-4600a-1-iii
    // angle: failure
    for (const [label, fail] of Object.entries(FAILURES)) {
      serveFour(stub);
      const good = await renderRunsPage();
      for (const id of FOUR_IDS) expect(textOf(good.container), label).toContain(id);
      cleanup();

      fail();
      const { container } = await renderRunsPage();
      expect(textOf(container), label).toContain("Run list unavailable");
      expectNothingAboutRuns(container, label);
      cleanup();
    }
  });

  it("test_retry_after_recovery_shows_the_four_runs", async () => {
    // covers: BO-4600a-1-iii
    // angle: criterion
    const reload = vi.fn();
    vi.stubGlobal("location", {
      href: "http://localhost/runs",
      pathname: "/runs",
      search: "",
      hash: "",
      origin: "http://localhost",
      reload,
      assign: reload,
      replace: reload,
    });
    FAILURES["non-zero exit"]();
    const failed = await renderRunsPage();
    expectUnavailable(failed.container, "before recovery");

    serveFour(stub);
    const control = tryAgainControl();
    const freshRead = () =>
      nav.refresh.mock.calls.length > 0 ||
      nav.revalidate.mock.calls.length > 0 ||
      reload.mock.calls.length > 0 ||
      [...nav.push.mock.calls, ...nav.replace.mock.calls].some((c) => c[0] === "/runs") ||
      control.getAttribute("href") === "/runs" ||
      control.closest("form")?.getAttribute("action") === "/runs";
    if (!control.getAttribute("href")) fireEvent.click(control);
    await waitFor(() => expect(freshRead(), "try again asks the server to read anew").toBe(true), { timeout: 3000 });
    cleanup();

    const { container } = await renderRunsPage();
    for (const id of FOUR_IDS) expect(rowOf(container, id)).toBeTruthy();
    expect(textOf(container)).not.toContain("Run list unavailable");
    expect(stub.calls().filter((c) => c[0] === "list").length).toBeGreaterThanOrEqual(2);
  });

  it("test_runs_page_reports_a_failing_run_command", async () => {
    // covers: BO-4600a-1-iii
    // angle: reachability
    stub.reply(["list"], { stdout: "", exitCode: 1, stderr: "boom" });
    const { container } = await renderRunsPage(); // the page must not throw
    expect(stub.calls()).toContainEqual(["list"]);
    expectUnavailable(container, "exit 1");
    expectNothingAboutRuns(container, "exit 1");
  });
});

describe("run list screen when status calls hang", () => {
  /** `list` answers at once; every `status` call records its pid and hangs. */
  function hangStatus(ids: string[]) {
    const runs = ids.map((run_id) => ({ run_id, route: "plan_feature", status: "waiting_human", markers: [] }));
    const list = JSON.stringify(JSON.stringify({ runs }) + "\n");
    fs.writeFileSync(
      path.join(stub.root, ".leafcutter", "bin", "stub.cjs"),
      `const fs = require("node:fs"), path = require("node:path");
if (process.argv[2] === "list") process.stdout.write(${list});
else {
  fs.appendFileSync(path.join(__dirname, "pids"), process.pid + "\\n");
  setTimeout(() => {}, ${HANG_MS});
}
`,
    );
  }
  const alive = (pid: number) => {
    try {
      process.kill(pid, 0);
      return true;
    } catch {
      return false;
    }
  };

  it("test_hanging_status_calls_share_one_wait_and_the_list_is_still_shown", async () => {
    // covers: BO-4600a-1-iii
    // angle: failure
    // Five runs: one more than are asked at once, so a wait per call takes two waits.
    const ids = [1, 2, 3, 4, 5].map((n) => `pf-hang-${n}`);
    hangStatus(ids);
    const { container } = await renderRunsPage();
    const done = Date.now();
    const pidFile = path.join(stub.root, ".leafcutter", "bin", "pids");
    // From the first status call on, so that a loaded machine's start-up does not
    // count. A wait per call takes two waits of 30 s from there.
    expect(done - fs.statSync(pidFile).birthtimeMs, "one wait for all status calls").toBeLessThan(55_000);
    for (const id of ids) expect(textOf(rowOf(container, id)), id).toMatch(/could not be read.*30 seconds/i);
    const pids = fs
      .readFileSync(pidFile, "utf8")
      .split("\n")
      .filter(Boolean)
      .map(Number);
    expect(pids.length, "no call is started after the wait is over").toBeLessThanOrEqual(4);
    await waitFor(() => expect(pids.filter(alive), "processes ended").toEqual([]), { timeout: 5000 });
  });
});
