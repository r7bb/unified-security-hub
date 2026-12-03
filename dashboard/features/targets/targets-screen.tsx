"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CopyButton } from "@/components/ui/copy-button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { useTargetList } from "@/features/catalog/queries";
import { QueryNotice } from "@/features/query-notice";
import { hub, type TargetCreated } from "@/lib/api/client";
import { useSelection } from "@/stores/selection";

export function TargetsScreen() {
  const requester = useSelection((state) => state.requester);
  const setRequester = useSelection((state) => state.setRequester);
  const queryClient = useQueryClient();
  const targets = useTargetList();
  const [baseUrl, setBaseUrl] = useState("");
  const [created, setCreated] = useState<TargetCreated | null>(null);
  const [messages, setMessages] = useState<Record<string, string>>({});

  const register = useMutation({
    mutationFn: () =>
      hub<TargetCreated>("/targets", { method: "POST", body: JSON.stringify({ base_url: baseUrl.trim(), owner: requester }) }),
    onSuccess: (result) => {
      setCreated(result);
      setBaseUrl("");
      void queryClient.invalidateQueries({ queryKey: ["targets"] });
    },
  });

  const verify = useMutation({
    mutationFn: (id: string) => hub<{ verified: boolean }>(`/targets/${encodeURIComponent(id)}/verify`, { method: "POST" }).then((result) => ({ id, result })),
    onSuccess: ({ id, result }) => {
      if (result.verified === false) {
        setMessages((current) => ({ ...current, [id]: "The token was not found at that address yet." }));
        return;
      }
      void queryClient.invalidateQueries({ queryKey: ["targets"] });
      setMessages((current) => ({ ...current, [id]: "Verified. You can scan this target now." }));
    },
    onError: (error: Error, id) => setMessages((current) => ({ ...current, [id]: error.message })),
  });

  function onRegister(event: FormEvent) {
    event.preventDefault();
    register.mutate();
  }

  return (
    <div className="grid max-w-2xl gap-6">
      <PageHeader
        title="Targets"
        description="Pentests run only against APIs you own. Register the base URL, publish the token we give you, then verify."
      />
      <Panel className="p-6">
        <form onSubmit={onRegister} className="grid gap-4">
          <h2 className="flex items-center gap-2.5 text-lg font-semibold">
            <span className="grid h-6 w-6 place-items-center rounded-full bg-tide text-xs text-white">1</span>
            Register an API
          </h2>
          <Field>
            <Label htmlFor="url">Base URL</Label>
            <Input id="url" value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="http://10.0.0.8:3000" required />
          </Field>
          <Field>
            <Label htmlFor="owner">Owner</Label>
            <Input id="owner" value={requester} onChange={(event) => setRequester(event.target.value)} autoComplete="name" required />
          </Field>
          <Button type="submit" disabled={register.isPending} className="justify-self-start">
            {register.isPending ? "Registering" : "Register target"}
          </Button>
          {register.error ? (
            <p className="rounded-lg bg-signal-tint px-3 py-2 text-sm text-signal" role="alert">
              {(register.error as Error).message}
            </p>
          ) : null}
        </form>
        {created ? (
          <div className="mt-5 grid gap-2 rounded-lg bg-canvas p-4 text-sm">
            <p>{created.instructions}</p>
            <p className="flex items-start justify-between gap-2 rounded-md bg-surface px-3 py-2 font-mono text-xs">
              <span className="break-all">{created.token}</span>
              <CopyButton value={created.token} label="Copy token" />
            </p>
            <p className="text-xs text-muted">The token is shown once. Publish it, then use Verify below.</p>
          </div>
        ) : null}
      </Panel>
      <Panel className="p-6">
        <h2 className="flex items-center gap-2.5 text-lg font-semibold">
          <span className="grid h-6 w-6 place-items-center rounded-full bg-tide text-xs text-white">2</span>
          Verify ownership
        </h2>
        <div className="mt-3">
          <QueryNotice
            isLoading={targets.isLoading}
            error={targets.error}
            empty={targets.data?.length === 0}
            emptyText="No targets registered yet. Register one above."
          />
        </div>
        {targets.data && targets.data.length > 0 ? (
          <ul className="mt-3 divide-y divide-line">
            {targets.data.map((target) => (
              <li key={target.target_id} className="grid gap-1.5 py-3">
                <div className="flex flex-wrap items-center gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{target.base_url}</p>
                    <p className="flex items-center gap-1 font-mono text-xs text-muted">
                      {target.target_id.slice(0, 8)}
                      <CopyButton value={target.target_id} label="Copy target id" />
                      {target.owner ? <span className="font-sans">, owner {target.owner}</span> : null}
                    </p>
                  </div>
                  <Badge value={target.verified ? "COMPLETED" : "QUEUED"} label={target.verified ? "verified" : "not verified"} />
                  {!target.verified ? (
                    <Button
                      size="sm"
                      disabled={verify.isPending && verify.variables === target.target_id}
                      onClick={() => verify.mutate(target.target_id)}
                    >
                      {verify.isPending && verify.variables === target.target_id ? "Checking" : "Verify"}
                    </Button>
                  ) : null}
                </div>
                {messages[target.target_id] ? (
                  <p className="text-sm" role="status">
                    {messages[target.target_id]}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
      </Panel>
    </div>
  );
}
