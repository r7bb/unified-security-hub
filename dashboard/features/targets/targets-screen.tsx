"use client";

import { useMutation } from "@tanstack/react-query";
import { FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { hub, type TargetCreated } from "@/lib/api/client";

export function TargetsScreen() {
  const [baseUrl, setBaseUrl] = useState("");
  const [owner, setOwner] = useState("");
  const [targetId, setTargetId] = useState("");
  const [created, setCreated] = useState<TargetCreated | null>(null);
  const [verifyMessage, setVerifyMessage] = useState("");

  const register = useMutation({
    mutationFn: () => hub<TargetCreated>("/targets", { method: "POST", body: JSON.stringify({ base_url: baseUrl, owner }) }),
    onSuccess: (result) => {
      setCreated(result);
      setTargetId(result.target_id);
      setVerifyMessage("");
    },
  });

  const verify = useMutation({
    mutationFn: () => hub<{ verified: boolean }>(`/targets/${targetId}/verify`, { method: "POST" }),
    onSuccess: () => setVerifyMessage("Target verified. You can use this id on a scan."),
    onError: (error: Error) => setVerifyMessage(error.message),
  });

  function onRegister(event: FormEvent) {
    event.preventDefault();
    register.mutate();
  }

  return (
    <div className="grid max-w-xl gap-8">
      <form onSubmit={onRegister} className="grid gap-4">
        <h1 className="text-2xl font-semibold">Register an API</h1>
        <p className="text-sm text-muted">Pentests run only after this host serves the token we give you.</p>
        <Field>
          <Label htmlFor="url">Base URL</Label>
          <Input id="url" value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="http://10.0.0.8:3000" required />
        </Field>
        <Field>
          <Label htmlFor="owner">Owner</Label>
          <Input id="owner" value={owner} onChange={(event) => setOwner(event.target.value)} required />
        </Field>
        <Button type="submit" disabled={register.isPending}>
          {register.isPending ? "Registering" : "Register target"}
        </Button>
        {register.error ? (
          <p className="text-sm text-signal" role="alert">
            {(register.error as Error).message}
          </p>
        ) : null}
      </form>
      {created ? (
        <section className="grid gap-2 border-t border-line pt-4 text-sm">
          <p>{created.instructions}</p>
          <p className="break-all font-mono">{created.token}</p>
          <p className="font-mono text-muted">{created.target_id}</p>
        </section>
      ) : null}
      <form
        className="grid gap-3 border-t border-line pt-4"
        onSubmit={(event) => {
          event.preventDefault();
          verify.mutate();
        }}
      >
        <h2 className="text-lg font-semibold">Verify</h2>
        <Field>
          <Label htmlFor="target-id">Target id</Label>
          <Input id="target-id" value={targetId} onChange={(event) => setTargetId(event.target.value)} required />
        </Field>
        <Button type="submit" disabled={verify.isPending}>
          {verify.isPending ? "Checking" : "Verify ownership"}
        </Button>
        {verifyMessage ? <p className="text-sm">{verifyMessage}</p> : null}
      </form>
    </div>
  );
}
