"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect } from "react";

import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { QueryNotice } from "@/features/query-notice";
import { JobDetails } from "@/features/scans/job-details";
import { hub, type Job } from "@/lib/api/client";
import { formatTime, shortId } from "@/lib/format";
import { pollInterval } from "@/lib/polling";
import { useSelection } from "@/stores/selection";

// The page the processor links to from a pull request comment, a commit status and an alert email (/scans/<job id>).
// It polls the one job as in D20 and points the project and branch pickers at it, so Findings shows the same scan.
export function JobScreen({ jobId }: { jobId: string }) {
  const setProject = useSelection((state) => state.setProject);
  const setBranch = useSelection((state) => state.setBranch);
  const job = useQuery({
    queryKey: ["scan", jobId],
    queryFn: () => hub<Job>(`/scans/${encodeURIComponent(jobId)}`),
    refetchInterval: (query) => pollInterval(query.state.data ? [query.state.data] : undefined),
  });

  useEffect(() => {
    if (job.data?.project && job.data.branch) {
      setProject(job.data.project);
      setBranch(job.data.branch);
    }
  }, [job.data?.project, job.data?.branch, setProject, setBranch]);

  return (
    <div className="grid max-w-3xl gap-6">
      <PageHeader
        title={`Scan ${shortId(jobId)}`}
        description={job.data ? `${job.data.project}, branch ${job.data.branch}` : "Status and results of one scan."}
      />
      <QueryNotice isLoading={job.isLoading} error={job.error} />
      {job.data ? (
        <Panel className="overflow-hidden">
          <div className="flex flex-wrap items-center gap-3 px-4 py-3.5">
            <Badge value={job.data.status} />
            <span className="text-sm text-muted">
              {job.data.requester || "Unknown requester"}, started {formatTime(job.data.created_at)}
            </span>
          </div>
          <JobDetails job={job.data} />
        </Panel>
      ) : null}
      <Link href="/scans" className="w-fit text-sm font-medium text-tide underline-offset-2 hover:underline">
        All scans for this project
      </Link>
    </div>
  );
}
