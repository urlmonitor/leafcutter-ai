"use client";

/**
 * Shown when the run command gives no usable answer (BO-4600a-1-iii, g-3-i). It
 * must never look like an empty list. "Try again" asks the server to read anew.
 */
import * as React from "react";
import { useRouter } from "next/navigation";
import { RotateCw, TriangleAlert } from "lucide-react";
import { cn } from "@/lib/utils";

export function RunListUnavailable({
  cause,
  title = "Run list unavailable",
  explanation = "The runs could not be read. This is not an empty list: the list is simply not available.",
}: {
  cause: string;
  title?: string;
  explanation?: string;
}) {
  const router = useRouter();
  const [pending, startTransition] = React.useTransition();
  return (
    <div
      role="alert"
      className="flex flex-col items-center rounded-xl border border-dashed border-destructive/50 bg-destructive/5 px-6 py-14 text-center"
    >
      <TriangleAlert className="mb-3 h-6 w-6 text-destructive" aria-hidden />
      <p className="text-sm font-semibold text-foreground">{title}</p>
      <p className="mt-2 max-w-lg text-sm text-muted-foreground">
        {explanation}
      </p>
      <p className="mt-3 max-w-2xl break-words font-mono text-xs text-muted-foreground">{cause}</p>
      <button
        type="button"
        onClick={() => startTransition(() => router.refresh())}
        aria-busy={pending}
        className="mt-5 inline-flex items-center gap-2 rounded-lg border border-border bg-secondary/50 px-4 py-2 text-sm font-medium text-foreground transition-colors hover:border-primary/50 hover:bg-secondary active:bg-secondary/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <RotateCw className={cn("h-4 w-4", pending && "animate-spin")} aria-hidden />
        Try again
      </button>
    </div>
  );
}
