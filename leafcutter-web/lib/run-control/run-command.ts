/**
 * The one place Atlas starts the project's run command (ADR-085): read-only
 * calls, fixed argument lists, no shell, a bounded wait.
 *
 * Every failure (no launcher, non-zero exit, timeout, output that is not one
 * JSON object) comes back as `{ ok: false, cause }` so a caller can never
 * mistake it for an empty answer.
 */
import "server-only";
import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { repoRoot } from "@/lib/data/repo";

export type RunCommandResult =
  | { ok: true; data: Record<string, unknown> }
  | { ok: false; cause: string };

/** The only calls Atlas may make here. */
export type ReadCall = readonly ["list"] | readonly ["status", string];

export const TIMEOUT_MS = 30_000;
const MAX_OUTPUT = 16 * 1024 * 1024;
const MAX_CAUSE = 300;

/** A run id reaches the command line, so only this narrow shape is passed on. */
const SAFE_RUN_ID = /^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/;

export function isSafeRunId(id: string): boolean {
  return SAFE_RUN_ID.test(id);
}

function killTree(child: ChildProcess): Promise<void> {
  const { pid } = child;
  if (pid === undefined) return Promise.resolve();
  if (process.platform !== "win32") {
    try {
      process.kill(-pid, "SIGKILL"); // the child leads its own process group
    } catch {
      child.kill("SIGKILL");
    }
    return Promise.resolve();
  }
  return new Promise((done) => {
    const killer = spawn("taskkill", ["/pid", String(pid), "/t", "/f"], { windowsHide: true, stdio: "ignore" });
    killer.on("error", () => {
      child.kill();
      done();
    });
    killer.on("close", () => done());
  });
}

function parseObject(text: string): Record<string, unknown> | null {
  try {
    const value: unknown = JSON.parse(text);
    return value !== null && typeof value === "object" && !Array.isArray(value)
      ? (value as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

/** The command's own words for a failure: `error` or `reason.text`, else its last stderr line. */
function detailOf(stdout: string, stderr: string): string {
  const answer = parseObject(stdout);
  const error = answer?.error ?? (answer?.reason as { text?: unknown } | undefined)?.text;
  const text =
    typeof error === "string" && error
      ? error
      : (stderr.trim().split(/\r?\n/).pop() ?? "");
  return text.length > MAX_CAUSE ? `${text.slice(0, MAX_CAUSE)}…` : text;
}

/** `deadline` (epoch ms) is the end of a wait that several calls share. */
export function runCommand(call: ReadCall, deadline?: number): Promise<RunCommandResult> {
  const fail = (cause: string): RunCommandResult => ({ ok: false, cause });
  if (call[0] === "status" && !isSafeRunId(call[1])) {
    return Promise.resolve(fail("The run id has characters that are not passed to the run command."));
  }

  const windows = process.platform === "win32";
  const root = repoRoot();
  // Relative to cwd, so no project path (spaces, "&", "(") is ever parsed by cmd.exe.
  const launcher = path.join(".leafcutter", "bin", windows ? "leafcutter.cmd" : "leafcutter");
  if (!fs.existsSync(path.join(root, launcher))) {
    return Promise.resolve(fail(`No run command at ${path.join(root, launcher)}.`));
  }

  const wait = deadline === undefined ? TIMEOUT_MS : deadline - Date.now();
  const tooLate =
    deadline === undefined
      ? `The run command did not answer within ${TIMEOUT_MS / 1000} seconds.`
      : `The run command did not answer within the ${TIMEOUT_MS / 1000} seconds this page waits for run states.`;
  if (wait <= 0) return Promise.resolve(fail(tooLate));

  return new Promise((resolve) => {
    const child = spawn(
      windows ? "cmd.exe" : path.join(root, launcher),
      windows ? ["/d", "/c", launcher, ...call] : [...call],
      { cwd: root, windowsHide: true, detached: !windows, stdio: ["ignore", "pipe", "pipe"] },
    );
    let stdout = "";
    let stderr = "";
    let settled = false;
    const settle = (result: RunCommandResult) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      resolve(result);
    };
    const abort = (cause: string) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      void killTree(child).then(() => resolve(fail(cause)));
    };
    const timer = setTimeout(() => abort(tooLate), wait);

    child.stdout?.setEncoding("utf8");
    child.stderr?.setEncoding("utf8");
    child.stdout?.on("data", (chunk: string) => {
      stdout += chunk;
      if (stdout.length > MAX_OUTPUT) abort("The run command's answer is too large.");
    });
    child.stderr?.on("data", (chunk: string) => {
      stderr = (stderr + chunk).slice(-4000);
    });
    child.on("error", (error) => settle(fail(`The run command could not be started: ${error.message}`)));
    child.on("close", (code) => {
      if (code !== 0) {
        const detail = detailOf(stdout, stderr);
        settle(fail(`The run command exited with code ${code ?? "none"}${detail ? `: ${detail}` : "."}`));
        return;
      }
      const data = parseObject(stdout);
      settle(data ? { ok: true, data } : fail("The run command's answer is not one complete JSON object."));
    });
  });
}
