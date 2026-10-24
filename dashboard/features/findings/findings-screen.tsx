"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { QueryNotice } from "@/features/query-notice";
import { hub, type FindingRecord } from "@/lib/api/client";
import { useSelection } from "@/stores/selection";

function hoursBetween(start?: string, end?: string) {
  if (!start || !end) return null;
  const span = Date.parse(end) - Date.parse(start);
  if (!Number.isFinite(span) || span < 0) return null;
  return span / 36e5;
}

export function FindingsScreen() {
  const project = useSelection((state) => state.project);
  const branch = useSelection((state) => state.branch);
  const enabled = project.trim().length > 0;
  const [status, setStatus] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [requester, setRequester] = useState("");
  const queryClient = useQueryClient();

  const findings = useQuery({
    queryKey: ["findings", project, branch, status],
    enabled,
    queryFn: () => {
      const params = new URLSearchParams({ project, branch });
      if (status) params.set("status", status);
      return hub<FindingRecord[]>(`/findings?${params.toString()}`);
    },
  });

  const summary = useMemo(() => {
    const rows = findings.data ?? [];
    const openHigh = rows.filter((row) => {
      const severity = row.severity || row.finding?.severity;
      return (severity === "HIGH" || severity === "CRITICAL") && (row.status === "NEW" || row.status === "OPEN" || row.status === "REGRESSED");
    }).length;
    const durations = rows
      .map((row) => hoursBetween(row.first_seen, row.fixed_at))
      .filter((value): value is number => value !== null);
    const meanHours = durations.length ? durations.reduce((sum, value) => sum + value, 0) / durations.length : null;
    return { openHigh, meanHours };
  }, [findings.data]);

  const suppress = useMutation({
    mutationFn: (fingerprint: string) =>
      hub("/findings/suppress", {
        method: "POST",
        body: JSON.stringify({ project, branch, fingerprint, reason, requester }),
      }),
    onSuccess: async () => {
      setOpenId(null);
      setReason("");
      await queryClient.invalidateQueries({ queryKey: ["findings", project, branch] });
    },
  });

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Findings</h1>
          <p className="mt-1 text-sm text-muted">
            {summary.openHigh} open high or critical
            {summary.meanHours !== null ? `, mean time to fix ${summary.meanHours.toFixed(1)} hours` : ""}
          </p>
        </div>
        <label className="grid gap-1 text-sm">
          Status
          <select
            className="h-10 rounded-md border border-line bg-foam px-3"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
          >
            <option value="">Any</option>
            {["NEW", "OPEN", "FIXED", "REGRESSED", "SUPPRESSED"].map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
        </label>
      </div>
      <QueryNotice
        isLoading={findings.isLoading}
        error={findings.error}
        empty={enabled && findings.data?.length === 0}
        emptyText="No findings for this filter."
      />
      {!enabled ? <p className="text-sm text-muted">Enter a project in the header.</p> : null}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[40rem] border-collapse text-left text-sm">
          <thead className="text-muted">
            <tr className="border-b border-line">
              <th className="py-2 pr-3 font-medium">Rule</th>
              <th className="py-2 pr-3 font-medium">Where</th>
              <th className="py-2 pr-3 font-medium">Severity</th>
              <th className="py-2 pr-3 font-medium">Status</th>
              <th className="py-2 font-medium"> </th>
            </tr>
          </thead>
          <tbody>
            {findings.data?.map((row) => {
              const where = row.finding?.file
                ? `${row.finding.file}${row.finding.line ? `:${row.finding.line}` : ""}`
                : row.finding?.endpoint || row.fingerprint;
              return (
                <tr key={row.fingerprint} className="border-b border-line align-top">
                  <td className="py-3 pr-3">
                    <p className="font-medium">{row.finding?.rule_id || "Finding"}</p>
                    <p className="text-muted">{row.finding?.message}</p>
                  </td>
                  <td className="py-3 pr-3 font-mono text-xs">{where}</td>
                  <td className="py-3 pr-3">
                    <Badge value={row.severity || row.finding?.severity || "UNKNOWN"} />
                  </td>
                  <td className="py-3 pr-3">
                    <Badge value={row.status} />
                  </td>
                  <td className="py-3 text-right">
                    {row.status !== "SUPPRESSED" ? (
                      <Button variant="quiet" size="sm" onClick={() => setOpenId(row.fingerprint)}>
                        Suppress
                      </Button>
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <Dialog open={openId !== null} onOpenChange={(open) => !open && setOpenId(null)}>
        <DialogContent>
          <DialogTitle>Suppress finding</DialogTitle>
          <DialogDescription>Record why this is a false positive. The pull request gate will ignore it.</DialogDescription>
          <form
            className="mt-4 grid gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              if (openId) suppress.mutate(openId);
            }}
          >
            <Field>
              <Label htmlFor="who">Your name</Label>
              <Input id="who" value={requester} onChange={(event) => setRequester(event.target.value)} required />
            </Field>
            <Field>
              <Label htmlFor="reason">Reason</Label>
              <Input id="reason" value={reason} minLength={5} onChange={(event) => setReason(event.target.value)} required />
            </Field>
            {suppress.error ? (
              <p className="text-sm text-signal" role="alert">
                {(suppress.error as Error).message}
              </p>
            ) : null}
            <Button type="submit" disabled={suppress.isPending}>
              {suppress.isPending ? "Saving" : "Suppress finding"}
            </Button>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
