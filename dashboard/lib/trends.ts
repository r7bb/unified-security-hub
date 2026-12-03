import type { Job } from "@/lib/api/client";

export type GateState = "passed" | "failed" | "none";

// One finished scan job, with the lifecycle counts of its scan types added together.
export type ScanPoint = {
  jobId: string;
  createdAt: string;
  scanTypes: string[];
  open: number;
  newOrRegressed: number;
  fixed: number;
  suppressed: number;
  gate: GateState;
};

export type TrendSummary = {
  completed: number;
  failed: number;
  gatePassRate: number | null;
  latestNewOrRegressed: number | null;
  fixedInRange: number;
};

function gateOf(job: Job): GateState {
  const gates = Object.values(job.results ?? {})
    .map((result) => result.gate_passed)
    .filter((passed): passed is boolean => typeof passed === "boolean");
  if (gates.length === 0) return "none";
  return gates.every(Boolean) ? "passed" : "failed";
}

// The API lists jobs newest first. A chart reads left to right in time, so this returns the newest `limit`
// completed jobs, oldest first. A job that failed or is still running has no counts to plot.
export function scanPoints(jobs: Job[], limit = 20): ScanPoint[] {
  return jobs
    .filter((job) => job.status === "COMPLETED" && job.results && Object.keys(job.results).length > 0)
    .slice(0, limit)
    .reverse()
    .map((job) => {
      const total = (name: string) =>
        Object.values(job.results ?? {}).reduce((sum, result) => sum + (result.counts?.[name] ?? 0), 0);
      return {
        jobId: job.job_id,
        createdAt: job.created_at ?? "",
        scanTypes: job.scan_types ?? Object.keys(job.results ?? {}),
        open: total("OPEN"),
        newOrRegressed: total("NEW") + total("REGRESSED"),
        fixed: total("FIXED"),
        suppressed: total("SUPPRESSED"),
        gate: gateOf(job),
      };
    });
}

export function summarize(jobs: Job[], points: ScanPoint[]): TrendSummary {
  const judged = points.filter((point) => point.gate !== "none");
  const passed = judged.filter((point) => point.gate === "passed").length;
  const latest = points[points.length - 1];
  return {
    completed: points.length,
    failed: jobs.filter((job) => job.status === "FAILED").length,
    gatePassRate: judged.length > 0 ? passed / judged.length : null,
    latestNewOrRegressed: latest ? latest.newOrRegressed : null,
    fixedInRange: points.reduce((sum, point) => sum + point.fixed, 0),
  };
}

const STEPS = [1, 2, 3, 4, 5, 6, 8, 10];
const TICK_COUNT = 4;

// Four equal whole-number intervals that hold the largest bar, so every tick is a value the axis really reaches.
export function axisFor(max: number): { ceiling: number; ticks: number[] } {
  const wanted = Number.isFinite(max) && max > 0 ? max / TICK_COUNT : 1;
  const power = 10 ** Math.floor(Math.log10(wanted));
  const step = Math.max(1, (STEPS.map((s) => s * power).find((s) => s >= wanted) ?? 10 * power));
  return { ceiling: step * TICK_COUNT, ticks: Array.from({ length: TICK_COUNT + 1 }, (_, index) => step * index) };
}
