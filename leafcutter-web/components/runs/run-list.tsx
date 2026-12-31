/**
 * The run list, in the order the run command gives (BO-4600a-1, BO-4600f-4).
 * Nothing is sorted: neighbouring runs of one section share a panel, so finished
 * and unreadable runs stand apart without moving.
 */
import * as React from "react";
import { Inbox } from "lucide-react";
import { EmptyState } from "@/components/ui/kit";
import { ROW_COLUMNS, RunRow } from "@/components/runs/run-row";
import { cn } from "@/lib/utils";
import type { Run } from "@/lib/data/runs";

const HEADINGS: Record<string, string> = {
  finished: "Finished · outside the queue",
  unreadable: "Unreadable · listed by name, with the reason",
};

const COLUMNS = ["#", "Run", "Priority", "State", "Progress", "Waiting for · reason", "Workspaces · branch"];

function sections(runs: Run[]) {
  const out: { key: string; runs: Run[] }[] = [];
  for (const run of runs) {
    const key = run.listSection && run.listSection in HEADINGS ? run.listSection : "open";
    const last = out[out.length - 1];
    if (last?.key === key) last.runs.push(run);
    else out.push({ key, runs: [run] });
  }
  return out;
}

export function RunList({ runs }: { runs: Run[] }) {
  if (runs.length === 0) {
    return (
      <EmptyState
        title="No runs yet"
        hint="The run command answered, and its list is empty."
        icon={<Inbox className="h-6 w-6" />}
      />
    );
  }
  return (
    <div className="space-y-6">
      {sections(runs).map((section, at) => {
        const heading = HEADINGS[section.key];
        const headingId = `runs-section-${at}`;
        // Without a list section from the command a run may well be finished.
        const unfinished = section.runs.every((run) => run.listSection === "queue");
        return (
          <section
            key={at}
            aria-label={unfinished ? "Unfinished runs" : undefined}
            aria-labelledby={heading ? headingId : undefined}
          >
            {heading && (
              <h2 id={headingId} className="eyebrow mb-2">
                {heading}
              </h2>
            )}
            <div className="panel overflow-hidden">
              {at === 0 && (
                <div
                  aria-hidden
                  className={cn("eyebrow hidden gap-x-4 border-b border-border bg-muted/30 px-5 py-3 xl:grid", ROW_COLUMNS)}
                >
                  {COLUMNS.map((column) => (
                    <span key={column}>{column}</span>
                  ))}
                </div>
              )}
              <ul>
                {section.runs.map((run, index) => (
                  <RunRow key={`${run.runId}-${index}`} run={run} />
                ))}
              </ul>
            </div>
          </section>
        );
      })}
    </div>
  );
}
