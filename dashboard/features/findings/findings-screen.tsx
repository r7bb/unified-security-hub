"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { Badge, severityColor } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { Select } from "@/components/ui/select";
import { QueryNotice } from "@/features/query-notice";
import { hub, type FindingRecord } from "@/lib/api/client";
import { toCsv } from "@/lib/csv";
import { cn } from "@/lib/utils";
import { useSelection } from "@/stores/selection";

const SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"];
const STATUSES = ["NEW", "OPEN", "FIXED", "REGRESSED", "SUPPRESSED"];
const REASONS = ["False positive", "Test or example code", "Accepted risk", "Will fix later"];
const OTHER = "Other";

function hoursBetween(start?: string, end?: string) {
  if (!start || !end) return null;
  const span = Date.parse(end) - Date.parse(start);
  if (!Number.isFinite(span) || span < 0) return null;
  return span / 36e5;
}

const severityOf = (row: FindingRecord) => (row.severity || row.finding?.severity || "UNKNOWN").toUpperCase();
const isOpen = (row: FindingRecord) => row.status === "NEW" || row.status === "OPEN" || row.status === "REGRESSED";
const whereOf = (row: FindingRecord) =>
  row.finding?.file
    ? `${row.finding.file}${row.finding.line ? `:${row.finding.line}` : ""}`
    : row.finding?.endpoint || row.fingerprint;

function Chips({
  label,
  options,
  value,
  onChange,
  names = {},
}: {
  label: string;
  options: string[];
  names?: Record<string, string>;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap items-center gap-1.5">
      <span className="mr-1 text-sm text-muted">{label}</span>
      {["", ...options].map((item) => (
        <button
          key={item || "any"}
          type="button"
          aria-pressed={value === item}
          onClick={() => onChange(item)}
          className={cn(
            "rounded-full border px-3 py-1 text-sm font-medium transition-colors",
            value === item ? "border-tide bg-tide text-white" : "border-line bg-surface text-muted hover:border-tide hover:text-tide",
          )}
        >
          {item ? (names[item] ?? item.charAt(0) + item.slice(1).toLowerCase()) : "All"}
        </button>
      ))}
    </div>
  );
}

export function FindingsScreen() {
  const project = useSelection((state) => state.project);
  const branch = useSelection((state) => state.branch);
  const requester = useSelection((state) => state.requester);
  const setRequester = useSelection((state) => state.setRequester);
  const remember = useSelection((state) => state.remember);
  const enabled = project.trim().length > 0 && branch.trim().length > 0;
  const [status, setStatus] = useState("");
  const [severity, setSeverity] = useState("");
  const [scanType, setScanType] = useState("");
  const [search, setSearch] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);
  const [choice, setChoice] = useState(REASONS[0]);
  const [custom, setCustom] = useState("");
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

  useEffect(() => {
    if (findings.data && findings.data.length > 0) remember(project.trim(), branch.trim());
  }, [findings.data, project, branch, remember]);

  // Severity, scan type and search narrow the list in the browser; status is filtered by the API.
  const rows = useMemo(() => {
    const needle = search.trim().toLowerCase();
    const rank = (row: FindingRecord) => {
      const index = SEVERITIES.indexOf(severityOf(row));
      return index === -1 ? SEVERITIES.length : index;
    };
    return (findings.data ?? [])
      .filter((row) => !severity || severityOf(row) === severity)
      .filter((row) => !scanType || row.scan_type === scanType)
      .filter(
        (row) =>
          !needle ||
          [row.finding?.rule_id, row.finding?.message, whereOf(row)].some((text) => text?.toLowerCase().includes(needle)),
      )
      .sort((a, b) => rank(a) - rank(b));
  }, [findings.data, severity, scanType, search]);

  const summary = useMemo(() => {
    const all = findings.data ?? [];
    const open = all.filter(isOpen);
    const openHigh = open.filter((row) => ["HIGH", "CRITICAL"].includes(severityOf(row))).length;
    const durations = all
      .map((row) => hoursBetween(row.first_seen, row.fixed_at))
      .filter((value): value is number => value !== null);
    const meanHours = durations.length ? durations.reduce((sum, value) => sum + value, 0) / durations.length : null;
    const bySeverity = new Map<string, number>();
    for (const row of open) bySeverity.set(severityOf(row), (bySeverity.get(severityOf(row)) ?? 0) + 1);
    return { openHigh, meanHours, openCount: open.length, bySeverity };
  }, [findings.data]);

  const suppress = useMutation({
    mutationFn: (fingerprint: string) =>
      hub("/findings/suppress", {
        method: "POST",
        body: JSON.stringify({ project, branch, fingerprint, reason: choice === OTHER ? custom : choice, requester }),
      }),
    onSuccess: async () => {
      setOpenId(null);
      setCustom("");
      await queryClient.invalidateQueries({ queryKey: ["findings", project, branch] });
    },
  });

  function exportCsv() {
    const csv = toCsv(
      ["rule", "message", "where", "severity", "status", "scan_type", "first_seen", "last_seen", "fingerprint"],
      rows.map((row) => [
        row.finding?.rule_id,
        row.finding?.message,
        whereOf(row),
        severityOf(row),
        row.status,
        row.scan_type,
        row.first_seen,
        row.last_seen,
        row.fingerprint,
      ]),
    );
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `findings-${project.replace(/[^A-Za-z0-9_-]+/g, "-")}-${branch.replace(/[^A-Za-z0-9_-]+/g, "-")}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  }

  const present = SEVERITIES.filter((name) => summary.bySeverity.has(name));
  const filtered = severity !== "" || scanType !== "" || search.trim() !== "";

  return (
    <div className="grid gap-6">
      <PageHeader
        title="Findings"
        description="Every issue the scanners have reported for this project, tracked until it is fixed or suppressed."
        actions={
          rows.length > 0 ? (
            <Button variant="outline" onClick={exportCsv}>
              <Download className="h-4 w-4" aria-hidden />
              Export CSV
            </Button>
          ) : null
        }
      />
      <Panel className="grid divide-y divide-line sm:grid-cols-3 sm:divide-x sm:divide-y-0">
        <div className="px-5 py-4">
          <p className="text-sm text-muted">Open high or critical</p>
          <p className={cn("mt-1 font-display text-3xl font-semibold", summary.openHigh > 0 && "text-sev-high")}>
            {summary.openHigh}
          </p>
        </div>
        <div className="px-5 py-4">
          <p className="text-sm text-muted">Open findings</p>
          <p className="mt-1 font-display text-3xl font-semibold">{summary.openCount}</p>
        </div>
        <div className="px-5 py-4">
          <p className="text-sm text-muted">Mean time to fix</p>
          <p className="mt-1 font-display text-3xl font-semibold">
            {summary.meanHours !== null ? `${summary.meanHours.toFixed(1)} h` : "No fixes yet"}
          </p>
        </div>
      </Panel>
      {summary.openCount > 0 ? (
        <div>
          <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full bg-line" role="img" aria-label="Open findings by severity">
            {present.map((name) => (
              <div
                key={name}
                className={severityColor[name]}
                style={{ width: `${((summary.bySeverity.get(name) ?? 0) / summary.openCount) * 100}%` }}
              />
            ))}
          </div>
          <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
            {present.map((name) => (
              <li key={name} className="flex items-center gap-1.5">
                <span className={cn("h-2 w-2 rounded-full", severityColor[name])} aria-hidden />
                {summary.bySeverity.get(name)} {name.toLowerCase()}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="grid gap-3">
        <div className="relative max-w-md">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden />
          <Input
            type="search"
            aria-label="Search findings"
            placeholder="Search by rule, message or file"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            className="pl-9"
          />
        </div>
        <Chips label="Status" options={STATUSES} value={status} onChange={setStatus} />
        <Chips label="Severity" options={SEVERITIES} value={severity} onChange={setSeverity} />
        <Chips label="Scanner" options={["sast", "pentest"]} names={{ sast: "Source code", pentest: "Pentest" }} value={scanType} onChange={setScanType} />
      </div>
      <QueryNotice
        isLoading={findings.isLoading}
        error={findings.error}
        empty={enabled && findings.data?.length === 0}
        emptyText="No findings for this status."
      />
      {!enabled ? (
        <p className="rounded-lg border border-dashed border-line px-4 py-10 text-center text-sm text-muted">
          Pick a project and branch at the top to see its findings.
        </p>
      ) : null}
      {findings.data && findings.data.length > 0 && rows.length === 0 ? (
        <p className="rounded-lg border border-dashed border-line px-4 py-10 text-center text-sm text-muted">
          Nothing matches these filters.{" "}
          <button
            type="button"
            className="font-medium text-tide hover:underline"
            onClick={() => {
              setSeverity("");
              setScanType("");
              setSearch("");
            }}
          >
            Clear filters
          </button>
        </p>
      ) : null}
      {rows.length > 0 ? (
        <div>
          <p className="mb-2 text-sm text-muted">
            Showing {rows.length}
            {filtered && findings.data ? ` of ${findings.data.length}` : ""} findings, most severe first
          </p>
          <Panel className="overflow-x-auto">
            <table className="w-full min-w-[44rem] border-collapse text-left text-sm">
              <thead className="bg-canvas/70 text-xs text-muted">
                <tr className="border-b border-line">
                  <th className="py-2.5 pl-5 pr-3 font-medium">Finding</th>
                  <th className="py-2.5 pr-3 font-medium">Where</th>
                  <th className="py-2.5 pr-3 font-medium">Severity</th>
                  <th className="py-2.5 pr-3 font-medium">Status</th>
                  <th className="py-2.5 pr-4 font-medium">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const level = severityOf(row);
                  return (
                    <tr key={row.fingerprint} className="border-b border-line align-top last:border-b-0 hover:bg-canvas/40">
                      <td className="relative py-3.5 pl-5 pr-3">
                        <span className={cn("absolute inset-y-0 left-0 w-1", severityColor[level] ?? "bg-line")} aria-hidden />
                        <p className="font-medium">{row.finding?.rule_id || "Finding"}</p>
                        <p className="mt-0.5 max-w-md text-muted">{row.finding?.message}</p>
                      </td>
                      <td className="max-w-[16rem] break-all py-3.5 pr-3 font-mono text-xs text-muted">{whereOf(row)}</td>
                      <td className="py-3.5 pr-3">
                        <Badge value={level} />
                      </td>
                      <td className="py-3.5 pr-3">
                        <Badge value={row.status} />
                      </td>
                      <td className="py-3 pr-4 text-right">
                        {row.status !== "SUPPRESSED" ? (
                          <Button variant="outline" size="sm" onClick={() => {
                              suppress.reset();
                              setOpenId(row.fingerprint);
                            }}>
                            Suppress
                          </Button>
                        ) : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </Panel>
        </div>
      ) : null}
      <Dialog open={openId !== null} onOpenChange={(open) => !open && setOpenId(null)}>
        <DialogContent>
          <DialogTitle>Suppress finding</DialogTitle>
          <DialogDescription>The pull request gate will ignore this finding. The reason is kept on record.</DialogDescription>
          <form
            className="mt-4 grid gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              if (openId) suppress.mutate(openId);
            }}
          >
            <Field>
              <Label htmlFor="reason">Reason</Label>
              <Select id="reason" value={choice} onChange={(event) => setChoice(event.target.value)}>
                {[...REASONS, OTHER].map((item) => (
                  <option key={item}>{item}</option>
                ))}
              </Select>
            </Field>
            {choice === OTHER ? (
              <Field>
                <Label htmlFor="custom">Explain</Label>
                <Input id="custom" value={custom} minLength={5} onChange={(event) => setCustom(event.target.value)} required />
              </Field>
            ) : null}
            <Field>
              <Label htmlFor="who">Your name</Label>
              <Input id="who" value={requester} onChange={(event) => setRequester(event.target.value)} required />
            </Field>
            {suppress.error ? (
              <p className="rounded-lg bg-signal-tint px-3 py-2 text-sm text-signal" role="alert">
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
