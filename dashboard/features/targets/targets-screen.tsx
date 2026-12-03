"use client";

import { useMutation } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { FormEvent, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CopyButton } from "@/components/ui/copy-button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { hub, type TargetCreated } from "@/lib/api/client";
import { useSelection } from "@/stores/selection";
import { useTargets } from "@/stores/targets";

export function TargetsScreen() {
  const requester = useSelection((state) => state.requester);
  const setRequester = useSelection((state) => state.setRequester);
  const { targets, save, markVerified, remove } = useTargets();
  const [baseUrl, setBaseUrl] = useState("");
  const [created, setCreated] = useState<TargetCreated | null>(null);
  const [manualId, setManualId] = useState("");
  const [messages, setMessages] = useState<Record<string, string>>({});

  const register = useMutation({
    mutationFn: () =>
      hub<TargetCreated>("/targets", { method: "POST", body: JSON.stringify({ base_url: baseUrl.trim(), owner: requester }) }),
    onSuccess: (result) => {
      setCreated(result);
      setBaseUrl("");
      save({ id: result.target_id, baseUrl: result.base_url || baseUrl.trim(), owner: requester, verified: false });
    },
  });

  const verify = useMutation({
    mutationFn: (id: string) => hub<{ verified: boolean }>(`/targets/${encodeURIComponent(id)}/verify`, { method: "POST" }).then((result) => ({ id, result })),
    onSuccess: ({ id, result }) => {
      if (result.verified === false) {
        setMessages((current) => ({ ...current, [id]: "The token was not found at that address yet." }));
        return;
      }
      if (!useTargets.getState().targets.some((item) => item.id === id)) {
        save({ id, baseUrl: "Registered elsewhere", owner: "", verified: true });
      }
      markVerified(id);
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
        {targets.length === 0 ? (
          <p className="mt-3 text-sm text-muted">Targets you register in this browser appear here, ready to verify.</p>
        ) : (
          <>
          <p className="mt-3 text-xs text-muted">
            Saved in this browser only. If the stack was redeployed, a target below may no longer exist: forget it and register again.
          </p>
          <ul className="mt-3 divide-y divide-line">
            {targets.map((target) => (
              <li key={target.id} className="grid gap-1.5 py-3">
                <div className="flex flex-wrap items-center gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{target.baseUrl}</p>
                    <p className="flex items-center gap-1 font-mono text-xs text-muted">
                      {target.id.slice(0, 8)}
                      <CopyButton value={target.id} label="Copy target id" />
                      {target.owner ? <span className="font-sans">, owner {target.owner}</span> : null}
                    </p>
                  </div>
                  <Badge value={target.verified ? "COMPLETED" : "QUEUED"} label={target.verified ? "verified" : "not verified"} />
                  {!target.verified ? (
                    <Button size="sm" disabled={verify.isPending && verify.variables === target.id} onClick={() => verify.mutate(target.id)}>
                      {verify.isPending && verify.variables === target.id ? "Checking" : "Verify"}
                    </Button>
                  ) : null}
                  <button
                    type="button"
                    aria-label={`Forget ${target.baseUrl}`}
                    title="Forget in this browser"
                    className="rounded p-1.5 text-muted hover:bg-canvas hover:text-signal"
                    onClick={() => remove(target.id)}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
                {messages[target.id] ? (
                  <p className="text-sm" role="status">
                    {messages[target.id]}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
          </>
        )}
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer font-medium text-tide">Verify a target registered elsewhere</summary>
          <form
            className="mt-3 flex flex-wrap items-end gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              verify.mutate(manualId.trim());
            }}
          >
            <Field className="min-w-0 flex-1">
              <Label htmlFor="target-id">Target id</Label>
              <Input id="target-id" value={manualId} onChange={(event) => setManualId(event.target.value)} required />
            </Field>
            <Button type="submit" variant="outline" disabled={verify.isPending}>
              Verify
            </Button>
          </form>
          {manualId.trim() && messages[manualId.trim()] ? (
            <p className="mt-2" role="status">
              {messages[manualId.trim()]}
            </p>
          ) : null}
        </details>
      </Panel>
    </div>
  );
}
