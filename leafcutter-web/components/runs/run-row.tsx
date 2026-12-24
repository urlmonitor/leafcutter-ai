/**
 * One row of the run list, and the pieces of it that the run page shows too.
 * State codes, waiting lines and reasons are shown as given; no step counts.
 */
import * as React from "react";
import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { Badge } from "@/components/ui/kit";
import type { Run, RunWaiting } from "@/lib/data/runs";
import type { Tone } from "@/lib/status";

// Colour only: the badge text is always the command's own state code. Class
// names are written out so that Tailwind can see them.
const tone = (hsl: string, text: string, bg: string, border: string, dot: string): Tone => ({
  label: "",
  hsl,
  text,
  bg,
  border,
  dot,
});

const STATE_TONE: Record<string, Tone> = {
  running: tone("var(--warning)", "text-warning", "bg-warning/10", "border-warning/30", "bg-warning"),
  waiting_human: tone("var(--info)", "text-info", "bg-info/10", "border-info/30", "bg-info"),
  waiting_host: tone("var(--chart-4)", "text-chart-4", "bg-chart-4/10", "border-chart-4/30", "bg-chart-4"),
  completed: tone("var(--success)", "text-success", "bg-success/10", "border-success/30", "bg-success"),
  done: tone("var(--success)", "text-success", "bg-success/10", "border-success/30", "bg-success"),
  failed: tone("var(--destructive)", "text-destructive", "bg-destructive/10", "border-destructive/30", "bg-destructive"),
};

export function StateBadge({ run }: { run: Pick<Run, "status" | "unreadable"> }) {
  if (run.unreadable) {
    return (
      <Badge tone={STATE_TONE.failed} dot>
        unreadable
      </Badge>
    );
  }
  return (
    <Badge tone={run.status ? STATE_TONE[run.status] : undefined} dot>
      {run.status ?? "state not given"}
    </Badge>
  );
}

/** "2026-12-01T08:11:00Z" reads "2026-12-01 08:11 UTC"; anything else is shown as given. */
export function readableTime(iso: string): string {
  const utc = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?(?:Z|\+00:00)$/.exec(iso);
  return utc ? `${utc[1]} ${utc[2]} UTC` : iso;
}

export function Timestamp({ at }: { at: string }) {
  return (
    <time dateTime={at} className="tabular-nums text-foreground/80">
      {readableTime(at)}
    </time>
  );
}

export function LabelledTime({ label, at }: { label: string; at: string | null }) {
  if (!at) return null;
  return (
    <span className="flex gap-2 lg:justify-end">
      <span>{label}</span>
      <Timestamp at={at} />
    </span>
  );
}

export function Waiting({ waiting, withQuestion = true }: { waiting: RunWaiting; withQuestion?: boolean }) {
  const { line, step, partyText, workText, problem } = waiting;
  const question = withQuestion ? waiting.question : null;
  const what = workText ?? question;
  return (
    <div className="space-y-1 text-sm">
      {step && (
        <p className="text-xs text-muted-foreground">
          At step <code className="font-mono text-foreground">{step}</code>
        </p>
      )}
      {line ? (
        <p className="text-foreground">
          <span className="text-muted-foreground">Waits for </span>
          {line}
        </p>
      ) : question && partyText ? (
        <>
          <p className="text-muted-foreground">A question waits for {partyText}</p>
          <p className="text-foreground">{question}</p>
        </>
      ) : partyText ? (
        <p className="text-foreground">
          <span className="text-muted-foreground">Waits for </span>
          {what ? `${partyText}: ${what}` : partyText}
        </p>
      ) : what ? (
        <p className="text-foreground">
          <span className="text-muted-foreground">Open question: </span>
          {what}
        </p>
      ) : null}
      {problem && (
        <p className="text-xs text-destructive">What it waits for could not be read. {problem}</p>
      )}
    </div>
  );
}

export function RunRow({ run }: { run: Run }) {
  const title = run.name ?? (run.runId || "(no run id)");
  const kind = run.runKind ?? run.route;
  return (
    <li className="relative grid gap-x-5 gap-y-2 border-b border-border/60 px-4 py-4 transition-colors last:border-b-0 hover:bg-secondary/50 active:bg-secondary/70 sm:px-5 lg:grid-cols-[minmax(0,1.3fr)_9.5rem_minmax(0,1.6fr)_15rem_1rem] lg:items-center">
      <div className="min-w-0">
        {run.linkable ? (
          // The stretched ::after makes the whole row the link's target.
          <Link
            href={`/runs/${run.runId}`}
            className="break-words text-sm font-medium text-foreground after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:rounded-lg focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring"
          >
            {title}
          </Link>
        ) : (
          <span className="break-words text-sm font-medium text-foreground">{title}</span>
        )}
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          {kind && <Badge>{kind}</Badge>}
          {run.name && run.name !== run.runId && <span className="break-all font-mono">{run.runId}</span>}
        </div>
      </div>
      <div>
        <StateBadge run={run} />
      </div>
      <div className="min-w-0 space-y-1 break-words">
        {run.waiting && <Waiting waiting={run.waiting} />}
        {run.reason && <p className="text-sm text-foreground/80">{run.reason}</p>}
      </div>
      <div className="space-y-0.5 text-xs text-muted-foreground">
        <LabelledTime label="Started" at={run.startedAt} />
        <LabelledTime label="Last change" at={run.lastChangeAt} />
      </div>
      <ChevronRight className="hidden h-4 w-4 text-muted-foreground lg:block" aria-hidden />
    </li>
  );
}
