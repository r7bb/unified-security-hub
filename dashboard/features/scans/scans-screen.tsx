"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { QueryNotice } from "@/features/query-notice";
import { hub, type Job, type ScanCreated } from "@/lib/api/client";
import { useSelection } from "@/stores/selection";

async function uploadZip(created: ScanCreated, file: File) {
  if (!created.upload) return;
  const body = new FormData();
  for (const [key, value] of Object.entries(created.upload.fields)) body.append(key, value);
  body.append("file", file);
  const response = await fetch(created.upload.url, { method: "POST", body });
  if (!response.ok) throw new Error("The upload to storage was rejected.");
  await hub(`/scans/${created.job_id}/start`, { method: "POST" });
}

export function ScansScreen() {
  const project = useSelection((state) => state.project);
  const branch = useSelection((state) => state.branch);
  const setProject = useSelection((state) => state.setProject);
  const setBranch = useSelection((state) => state.setBranch);
  const [requester, setRequester] = useState("");
  const [targetId, setTargetId] = useState("");
  const [sast, setSast] = useState(true);
  const [pentest, setPentest] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [message, setMessage] = useState("");
  const queryClient = useQueryClient();
  const enabled = project.trim().length > 0 && branch.trim().length > 0;

  const jobs = useQuery({
    queryKey: ["scans", project, branch],
    enabled,
    queryFn: () => hub<Job[]>(`/scans?project=${encodeURIComponent(project)}&branch=${encodeURIComponent(branch)}`),
  });

  const create = useMutation({
    mutationFn: async () => {
      const scanTypes = [sast ? "sast" : null, pentest ? "pentest" : null].filter(Boolean);
      const created = await hub<ScanCreated>("/scans", {
        method: "POST",
        body: JSON.stringify({
          project,
          branch,
          scan_types: scanTypes,
          requester,
          target_id: pentest ? targetId : undefined,
        }),
      });
      if (sast) {
        if (!file) throw new Error("Choose a zip of the source tree.");
        await uploadZip(created, file);
      }
      return created;
    },
    onSuccess: async (created) => {
      setMessage(`Scan ${created.job_id} is queued.`);
      await queryClient.invalidateQueries({ queryKey: ["scans", project, branch] });
    },
    onError: (error: Error) => setMessage(error.message),
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setProject(project.trim());
    setBranch(branch.trim());
    create.mutate();
  }

  return (
    <div className="grid gap-8 lg:grid-cols-[18rem_1fr]">
      <form onSubmit={onSubmit} className="grid gap-4">
        <h1 className="text-2xl font-semibold">Start a scan</h1>
        <Field>
          <Label htmlFor="requester">Requester</Label>
          <Input id="requester" value={requester} onChange={(event) => setRequester(event.target.value)} required />
        </Field>
        <fieldset className="grid gap-2 text-sm">
          <legend className="font-medium">Scanners</legend>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={sast} onChange={(event) => setSast(event.target.checked)} />
            Source code
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={pentest} onChange={(event) => setPentest(event.target.checked)} />
            Owned API
          </label>
        </fieldset>
        {sast ? (
          <Field>
            <Label htmlFor="zip">Source zip</Label>
            <Input
              id="zip"
              type="file"
              accept=".zip,application/zip"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            />
          </Field>
        ) : null}
        {pentest ? (
          <Field>
            <Label htmlFor="target">Verified target id</Label>
            <Input id="target" value={targetId} onChange={(event) => setTargetId(event.target.value)} required />
          </Field>
        ) : null}
        <Button type="submit" disabled={create.isPending || (!sast && !pentest)}>
          {create.isPending ? "Starting" : "Start scan"}
        </Button>
        {message ? <p className="text-sm">{message}</p> : null}
      </form>
      <section className="min-w-0">
        <h2 className="mb-3 text-lg font-semibold">Recent jobs</h2>
        <QueryNotice
          isLoading={jobs.isLoading}
          error={jobs.error}
          empty={enabled && jobs.data?.length === 0}
          emptyText="No scans for this project and branch yet."
        />
        {!enabled ? <p className="text-sm text-muted">Enter a project and branch to load jobs.</p> : null}
        <ul className="divide-y divide-line border-y border-line">
          {jobs.data?.map((job) => (
            <li key={job.job_id} className="grid gap-1 py-3 sm:grid-cols-[1fr_auto] sm:items-center">
              <div>
                <p className="font-mono text-sm">{job.job_id}</p>
                <p className="text-sm text-muted">
                  {job.requester || "Unknown requester"}
                  {job.created_at ? `, ${job.created_at}` : ""}
                </p>
              </div>
              <Badge value={job.status} />
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
