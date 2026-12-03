"use client";

import Link from "next/link";

import { CopyButton } from "@/components/ui/copy-button";
import type { Job } from "@/lib/api/client";
import { isHttps } from "@/lib/format";
import { cn } from "@/lib/utils";

export const typeLabel: Record<string, string> = { sast: "Source code", pentest: "Pentest" };

export function JobDetails({ job }: { job: Job }) {
  const results = Object.entries(job.results ?? {});
  const errors = Object.entries(job.errors ?? {});
  const links = Object.entries(job.report_links ?? {});
  return (
    <div className="grid gap-3 border-t border-line bg-canvas/50 px-4 py-3 text-sm">
      <p className="flex items-center gap-1 font-mono text-xs text-muted">
        {job.job_id}
        <CopyButton value={job.job_id} label="Copy job id" />
      </p>
      {results.map(([type, result]) => (
        <div key={type} className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <span className="w-24 font-medium">{typeLabel[type] ?? type}</span>
          {Object.entries(result.counts ?? {}).map(([name, count]) => (
            <span key={name} className="text-muted">
              <span className="font-medium text-ink">{count}</span> {name.toLowerCase()}
            </span>
          ))}
          {result.gate_passed !== undefined ? (
            <span
              className={cn(
                "rounded-full px-2.5 py-0.5 text-xs font-medium",
                result.gate_passed ? "bg-moss-tint text-moss" : "bg-signal-tint text-signal",
              )}
            >
              {result.gate_passed ? "Gate passed" : "Gate failed"}
            </span>
          ) : null}
        </div>
      ))}
      {errors.map(([type, text]) => (
        <p key={type} className="text-signal">
          {typeLabel[type] ?? type}: {text}
        </p>
      ))}
      {links.length > 0 ? (
        <p className="flex flex-wrap gap-3">
          {links
            .filter(([, href]) => isHttps(href))
            .map(([name, href]) => (
            <a key={name} href={href} className="font-medium text-tide underline-offset-2 hover:underline" target="_blank" rel="noreferrer">
              Download {name.toLowerCase()} report
            </a>
          ))}
        </p>
      ) : null}
      {results.length === 0 && errors.length === 0 ? (
        <p className="text-muted">No results yet. This list refreshes by itself until the scan ends.</p>
      ) : (
        <Link href="/findings" className="w-fit font-medium text-tide underline-offset-2 hover:underline">
          View findings
        </Link>
      )}
    </div>
  );
}
