"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CopyButton } from "@/components/ui/copy-button";
import { Dropzone } from "@/components/ui/dropzone";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { Select } from "@/components/ui/select";
import { QueryNotice } from "@/features/query-notice";
import { hub, type Job, type ScanCreated } from "@/lib/api/client";
import { formatTime, isHttps, shortId } from "@/lib/format";
import { pollInterval } from "@/lib/polling";
import { cn } from "@/lib/utils";
import { useSelection } from "@/stores/selection";
import { useTargets } from "@/stores/targets";

async function uploadZip(created: ScanCreated, file: File) {
  if (!created.upload) return;
  const body = new FormData();
  for (const [key, value] of Object.entries(created.upload.fields)) body.append(key, value);
  body.append("file", file);
  const response = await fetch(created.upload.url, { method: "POST", body });
  if (!response.ok) throw new Error(`Storage rejected the upload (${response.status}).`);
  await hub(`/scans/${encodeURIComponent(created.job_id)}/start`, { method: "POST" });
}

const MAX_UPLOAD_BYTES = 50 * 1024 * 1024;

const typeLabel: Record<string, string> = { sast: "Source code", pentest: "Pentest" };

function JobDetails({ job }: { job: Job }) {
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

export function ScansScreen() {
  const project = useSelection((state) => state.project);
  const branch = useSelection((state) => state.branch);
  const requester = useSelection((state) => state.requester);
  const setRequester = useSelection((state) => state.setRequester);
  const remember = useSelection((state) => state.remember);
  const targets = useTargets((state) => state.targets);
  const verified = targets.filter((target) => target.verified);
  const [targetId, setTargetId] = useState("");
  const [sast, setSast] = useState(true);
  const [pentest, setPentest] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [message, setMessage] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);
  // A job whose zip upload failed. Starting again retries it instead of creating a second job.
  const [waiting, setWaiting] = useState<{ created: ScanCreated; project: string; branch: string } | null>(null);
  const retry = waiting && waiting.project === project.trim() && waiting.branch === branch.trim() ? waiting.created : null;
  const queryClient = useQueryClient();
  const enabled = project.trim().length > 0 && branch.trim().length > 0;

  const jobs = useQuery({
    queryKey: ["scans", project, branch],
    enabled,
    queryFn: () => hub<Job[]>(`/scans?project=${encodeURIComponent(project)}&branch=${encodeURIComponent(branch)}`),
    refetchInterval: (query) => pollInterval(query.state.data),
  });

  useEffect(() => {
    if (jobs.data && jobs.data.length > 0) remember(project.trim(), branch.trim());
  }, [jobs.data, project, branch, remember]);

  const create = useMutation({
    mutationFn: async () => {
      const scanTypes = [sast ? "sast" : null, pentest ? "pentest" : null].filter(Boolean);
      if (sast && !file) throw new Error("Choose a zip of the source tree.");
      if (sast && file && file.size > MAX_UPLOAD_BYTES) throw new Error("That zip is over the 50 MB limit.");
      const created =
        retry ??
        (await hub<ScanCreated>("/scans", {
          method: "POST",
          body: JSON.stringify({
            project: project.trim(),
            branch: branch.trim(),
            scan_types: scanTypes,
            requester,
            target_id: pentest ? targetId : undefined,
          }),
        }));
      if (sast && file) {
        setWaiting({ created, project: project.trim(), branch: branch.trim() });
        await uploadZip(created, file);
      }
      setWaiting(null);
      return created;
    },
    onSuccess: async (created) => {
      remember(project.trim(), branch.trim());
      setFile(null);
      setMessage(`Scan ${shortId(created.job_id)} is queued. Its status updates below.`);
      await queryClient.invalidateQueries({ queryKey: ["scans", project, branch] });
    },
    onError: (error: Error) => {
      setMessage(error.message);
      void queryClient.invalidateQueries({ queryKey: ["scans", project, branch] });
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!enabled) {
      setMessage("Enter a project and branch at the top first.");
      return;
    }
    setMessage("");
    create.mutate();
  }

  return (
    <div className="grid gap-8">
      <PageHeader
        title="Scans"
        description="Upload source code or point a pentest at a target you own. Each scan is checked against the findings already on record."
      />
      <div className="grid items-start gap-6 lg:grid-cols-[20rem_1fr]">
        <Panel className="p-5">
          <form onSubmit={onSubmit} className="grid gap-4">
            <h2 className="text-lg font-semibold">Start a scan</h2>
            <Field>
              <Label htmlFor="requester">Your name</Label>
              <Input
                id="requester"
                value={requester}
                onChange={(event) => setRequester(event.target.value)}
                autoComplete="name"
                required
              />
            </Field>
            <fieldset className="grid gap-2 text-sm">
              <legend className="mb-1 font-medium">Scanners</legend>
              <label className="flex cursor-pointer items-center gap-2.5 rounded-lg border border-line px-3 py-2 has-[:checked]:border-tide has-[:checked]:bg-tide-tint">
                <input type="checkbox" className="h-4 w-4 accent-tide" checked={sast} onChange={(event) => setSast(event.target.checked)} />
                Source code
              </label>
              <label className="flex cursor-pointer items-center gap-2.5 rounded-lg border border-line px-3 py-2 has-[:checked]:border-tide has-[:checked]:bg-tide-tint">
                <input type="checkbox" className="h-4 w-4 accent-tide" checked={pentest} onChange={(event) => setPentest(event.target.checked)} />
                Owned API
              </label>
            </fieldset>
            {sast ? (
              <Field>
                <Label htmlFor="zip">Source zip</Label>
                <Dropzone id="zip" file={file} onFile={setFile} />
              </Field>
            ) : null}
            {pentest ? (
              <Field>
                <Label htmlFor="target">Target</Label>
                {verified.length > 0 ? (
                  <>
                    <Select id="target" value={targetId} onChange={(event) => setTargetId(event.target.value)} required>
                      <option value="">Choose a verified target</option>
                      {verified.map((target) => (
                        <option key={target.id} value={target.id}>
                          {target.baseUrl} ({target.owner})
                        </option>
                      ))}
                    </Select>
                    <p className="text-xs text-muted">Saved in this browser. After a redeploy, register and verify the target again.</p>
                  </>
                ) : (
                  <>
                    <Input id="target" value={targetId} onChange={(event) => setTargetId(event.target.value)} placeholder="Target id" required />
                    <p className="text-xs text-muted">
                      No verified targets saved in this browser. <Link href="/targets" className="font-medium text-tide hover:underline">Register one</Link> first.
                    </p>
                  </>
                )}
              </Field>
            ) : null}
            {retry ? (
              <p className="rounded-lg bg-signal-tint px-3 py-2 text-sm text-signal" role="status">
                Scan {shortId(retry.job_id)} is still waiting for its zip. Start scan tries the upload again.{" "}
                <button type="button" className="font-medium underline" onClick={() => setWaiting(null)}>
                  Discard it
                </button>
              </p>
            ) : null}
            <Button type="submit" disabled={create.isPending || (!sast && !pentest)}>
              {create.isPending ? "Starting" : retry ? "Retry upload" : "Start scan"}
            </Button>
            {message ? (
              <p className="rounded-lg bg-canvas px-3 py-2 text-sm" role="status">
                {message}
              </p>
            ) : null}
          </form>
        </Panel>
        <section className="min-w-0">
          <h2 className="mb-3 text-lg font-semibold">Recent jobs</h2>
          <QueryNotice
            isLoading={jobs.isLoading}
            error={jobs.error}
            empty={enabled && jobs.data?.length === 0}
            emptyText="No scans for this project and branch yet. Start one on the left."
          />
          {!enabled ? (
            <p className="rounded-lg border border-dashed border-line px-4 py-10 text-center text-sm text-muted">
              Pick a project and branch at the top to see its scans.
            </p>
          ) : null}
          {jobs.data && jobs.data.length > 0 ? (
            <Panel className="overflow-hidden">
              <ul className="divide-y divide-line">
                {jobs.data.map((job) => {
                  const open = expanded === job.job_id;
                  return (
                    <li key={job.job_id}>
                      <button
                        type="button"
                        aria-expanded={open}
                        onClick={() => setExpanded(open ? null : job.job_id)}
                        className="grid w-full gap-2 px-4 py-3.5 text-left transition-colors hover:bg-canvas/60 sm:grid-cols-[6.5rem_1fr_auto_auto] sm:items-center sm:gap-4"
                      >
                        <span className="justify-self-start">
                          <Badge value={job.status} />
                        </span>
                        <span className="min-w-0">
                          <span className="block font-mono text-sm">{shortId(job.job_id)}</span>
                          <span className="block truncate text-sm text-muted">
                            {job.requester || "Unknown requester"}
                            {job.scan_types?.length ? `, ${job.scan_types.map((type) => typeLabel[type] ?? type).join(" and ").toLowerCase()}` : ""}
                          </span>
                        </span>
                        <span className="text-sm text-muted sm:text-right">{formatTime(job.created_at)}</span>
                        <ChevronRight className={cn("hidden h-4 w-4 text-muted transition-transform sm:block", open && "rotate-90")} aria-hidden />
                      </button>
                      {open ? <JobDetails job={job} /> : null}
                    </li>
                  );
                })}
              </ul>
            </Panel>
          ) : null}
        </section>
      </div>
    </div>
  );
}
