/**
 * A stand-in for a project install whose run command (`leafcutter list|status`)
 * answers with fixed text, so the run screens are tested offline through the
 * real process boundary. Shared by the BO-4600a-1 and BO-4600g-3 test families.
 *
 * The launcher sits where a real install has it:
 *   <root>/.leafcutter/bin/leafcutter      (POSIX)
 *   <root>/.leafcutter/bin/leafcutter.cmd  (Windows)
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export interface StubReply {
  /** Printed on stdout as given; an object is printed as one JSON line. */
  stdout: unknown;
  exitCode?: number;
  stderr?: string;
}

export interface StubInstall {
  root: string;
  /** Set the answer for an exact argument list, e.g. ["list"] or ["status", id]. */
  reply(args: string[], reply: StubReply): void;
  /** Every argument list the command was called with, in order. */
  calls(): string[][];
  /** Remove the launcher, as in an install that has no run command. */
  removeCommand(): void;
  dispose(): void;
}

const STUB_SOURCE = `
const fs = require("node:fs");
const path = require("node:path");
const args = process.argv.slice(2);
fs.appendFileSync(path.join(__dirname, "calls.jsonl"), JSON.stringify(args) + "\\n");
const replies = JSON.parse(fs.readFileSync(path.join(__dirname, "replies.json"), "utf8"));
const reply = replies[JSON.stringify(args)];
if (!reply) {
  process.stderr.write("stub: no reply for " + JSON.stringify(args));
  process.exitCode = 97;
} else {
  if (reply.stderr) process.stderr.write(reply.stderr);
  process.stdout.write(typeof reply.stdout === "string" ? reply.stdout : JSON.stringify(reply.stdout) + "\\n");
  process.exitCode = reply.exitCode || 0;
}
`;

export function createStubInstall(): StubInstall {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "atlas-runs-"));
  const bin = path.join(root, ".leafcutter", "bin");
  fs.mkdirSync(bin, { recursive: true });
  // repoRoot() accepts a folder as a project only when it holds this file.
  fs.mkdirSync(path.join(root, "docs"), { recursive: true });
  fs.writeFileSync(path.join(root, "docs", "roadmap.json"), "{}\n");

  const repliesFile = path.join(bin, "replies.json");
  const callsFile = path.join(bin, "calls.jsonl");
  const replies: Record<string, StubReply> = {};
  fs.writeFileSync(repliesFile, "{}");
  fs.writeFileSync(path.join(bin, "stub.cjs"), STUB_SOURCE);

  const posix = path.join(bin, "leafcutter");
  const windows = path.join(bin, "leafcutter.cmd");
  fs.writeFileSync(posix, `#!/usr/bin/env sh\nexec "${process.execPath}" "$(dirname -- "$0")/stub.cjs" "$@"\n`);
  fs.chmodSync(posix, 0o755);
  fs.writeFileSync(windows, `@echo off\r\n"${process.execPath}" "%~dp0stub.cjs" %*\r\nexit /b %ERRORLEVEL%\r\n`);

  return {
    root,
    reply(args, reply) {
      replies[JSON.stringify(args)] = reply;
      fs.writeFileSync(repliesFile, JSON.stringify(replies));
    },
    calls() {
      if (!fs.existsSync(callsFile)) return [];
      return fs
        .readFileSync(callsFile, "utf8")
        .split("\n")
        .filter(Boolean)
        .map((line) => JSON.parse(line) as string[]);
    },
    removeCommand() {
      fs.rmSync(posix, { force: true });
      fs.rmSync(windows, { force: true });
    },
    dispose() {
      fs.rmSync(root, { recursive: true, force: true });
    },
  };
}
