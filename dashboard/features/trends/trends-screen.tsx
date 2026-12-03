"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { FindingsChart } from "@/features/trends/findings-chart";
import { QueryNotice } from "@/features/query-notice";
import { hub, type Job } from "@/lib/api/client";
import { formatTime, shortId } from "@/lib/format";
import { pollInterval } from "@/lib/polling";
import { scanPoints, summarize } from "@/lib/trends";
import { cn } from "@/lib/utils";
import { useSelection } from "@/stores/selection";

type View = "chart" | "table";

function Tile({ label, value, tone }: { label: string; value: string; tone?: "bad" | "good" }) {
  return (
    <div className="px-5 py-4">
      <p className="text-sm text-muted">{label}</p>
      <p className={cn("mt-1 font-display text-3xl font-semibold", tone === "bad" && "text-signal", tone === "good" && "text-moss")}>
        {value}
      </p>
    </div>
  );
}

export function TrendsScreen() {
  const project = useSelection((state) => state.project);
  const branch = useSelection((state) => state.branch);
  const enabled = project.trim().length > 0 && branch.trim().length > 0;
  const [view, setView] = useState<View>("chart");

  // Same key and request as the Scans page, so both share one cached list.
  const jobs = useQuery({
    queryKey: ["scans", project, branch],
    enabled,
    queryFn: () => hub<Job[]>(`/scans?project=${encodeURIComponent(project)}&branch=${encodeURIComponent(branch)}`),
    refetchInterval: (query) => pollInterval(query.state.data),
  });

  const points = useMemo(() => scanPoints(jobs.data ?? []), [jobs.data]);
  const summary = useMemo(() => summarize(jobs.data ?? [], points), [jobs.data, points]);
  const rate = summary.gatePassRate;

  return (
    <div className="grid gap-6">
      <PageHeader
        title="Trends"
        description="How findings and gate results change from scan to scan on this branch. The pull request gate fails on the red part of each bar."
      />
      <QueryNotice isLoading={jobs.isLoading} error={jobs.error} />
      {!enabled ? (
        <p className="rounded-lg border border-dashed border-line px-4 py-10 text-center text-sm text-muted">
          Pick a project and branch at the top to see its trends.
        </p>
      ) : null}
      {enabled && jobs.data && points.length === 0 && !jobs.isLoading ? (
        <p className="rounded-lg border border-dashed border-line px-4 py-10 text-center text-sm text-muted">
          No finished scans yet for this project and branch.{" "}
          <Link href="/scans" className="font-medium text-tide hover:underline">Start one</Link>.
        </p>
      ) : null}
      {points.length > 0 ? (
        <>
          <Panel className="grid divide-y divide-line sm:grid-cols-2 sm:divide-x sm:divide-y-0 lg:grid-cols-4">
            <Tile label="Finished scans shown" value={String(summary.completed)} />
            <Tile
              label="Gate pass rate"
              value={rate === null ? "No gate yet" : `${Math.round(rate * 100)}%`}
              tone={rate === null ? undefined : rate === 1 ? "good" : rate < 0.5 ? "bad" : undefined}
            />
            <Tile
              label="New or regressed, latest scan"
              value={String(summary.latestNewOrRegressed ?? 0)}
              tone={(summary.latestNewOrRegressed ?? 0) > 0 ? "bad" : "good"}
            />
            <Tile label="Fixed across these scans" value={String(summary.fixedInRange)} />
          </Panel>
          <Panel className="p-5">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-lg font-semibold">Findings in each scan</h2>
              <div role="group" aria-label="View" className="flex gap-1.5">
                {(["chart", "table"] as const).map((item) => (
                  <button
                    key={item}
                    type="button"
                    aria-pressed={view === item}
                    onClick={() => setView(item)}
                    className={cn(
                      "rounded-full border px-3 py-1 text-sm font-medium capitalize transition-colors",
                      view === item ? "border-tide bg-tide text-white" : "border-line bg-surface text-muted hover:border-tide hover:text-tide",
                    )}
                  >
                    {item}
                  </button>
                ))}
              </div>
            </div>
            {view === "chart" ? (
              <FindingsChart points={points} />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[34rem] border-collapse text-left text-sm">
                  <thead className="text-xs text-muted">
                    <tr className="border-b border-line">
                      <th className="py-2 pr-3 font-medium">Scan</th>
                      <th className="py-2 pr-3 text-right font-medium">New or regressed</th>
                      <th className="py-2 pr-3 text-right font-medium">Open</th>
                      <th className="py-2 pr-3 text-right font-medium">Fixed</th>
                      <th className="py-2 pr-3 text-right font-medium">Suppressed</th>
                      <th className="py-2 font-medium">Gate</th>
                    </tr>
                  </thead>
                  <tbody style={{ fontVariantNumeric: "tabular-nums" }}>
                    {[...points].reverse().map((point) => (
                      <tr key={point.jobId} className="border-b border-line last:border-b-0">
                        <td className="py-2.5 pr-3">
                          <Link href={`/scans/${encodeURIComponent(point.jobId)}`} className="font-medium text-tide hover:underline">
                            {formatTime(point.createdAt) || shortId(point.jobId)}
                          </Link>
                        </td>
                        <td className="py-2.5 pr-3 text-right">{point.newOrRegressed}</td>
                        <td className="py-2.5 pr-3 text-right">{point.open}</td>
                        <td className="py-2.5 pr-3 text-right">{point.fixed}</td>
                        <td className="py-2.5 pr-3 text-right">{point.suppressed}</td>
                        <td className="py-2.5">
                          {point.gate === "none" ? (
                            <span className="text-muted">None</span>
                          ) : (
                            <Badge value={point.gate === "passed" ? "COMPLETED" : "FAILED"} label={point.gate === "passed" ? "passed" : "failed"} />
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
          {summary.failed > 0 ? (
            <p className="text-sm text-muted">
              {summary.failed} scan{summary.failed === 1 ? "" : "s"} on this branch failed to finish and {summary.failed === 1 ? "is" : "are"} left out.
            </p>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
