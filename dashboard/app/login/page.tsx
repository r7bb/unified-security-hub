"use client";

import { ShieldCheck } from "lucide-react";
import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export default function LoginPage() {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError("");
    const response = await fetch("/login/session", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ password }),
    });
    setPending(false);
    if (!response.ok) {
      const body = (await response.json().catch(() => null)) as { message?: string } | null;
      setError(body?.message || "Sign-in failed.");
      return;
    }
    router.push("/scans");
    router.refresh();
  }

  return (
    <main className="grid min-h-screen md:grid-cols-[1.1fr_1fr]">
      <section className="relative hidden overflow-hidden bg-ink p-12 text-white md:flex md:flex-col md:justify-between">
        <div
          className="pointer-events-none absolute inset-0 opacity-[0.07]"
          style={{
            backgroundImage:
              "linear-gradient(#fff 1px, transparent 1px), linear-gradient(90deg, #fff 1px, transparent 1px)",
            backgroundSize: "40px 40px",
          }}
          aria-hidden
        />
        <div className="relative flex items-center gap-2.5">
          <span className="grid h-9 w-9 place-items-center rounded-lg bg-tide">
            <ShieldCheck className="h-5 w-5" aria-hidden />
          </span>
          <span className="font-display text-lg font-semibold">Unified Security Hub</span>
        </div>
        <div className="relative max-w-md">
          <p className="font-display text-4xl font-semibold leading-tight">Scan your code. Test what you own. Fix each finding once.</p>
          <p className="mt-4 text-[#AFC3CA]">
            Every finding is tracked from the first scan until it is fixed, so a pull request only fails on something new.
          </p>
        </div>
      </section>
      <section className="grid place-items-center bg-canvas px-4 py-12">
        <form onSubmit={onSubmit} className="grid w-full max-w-sm gap-5">
          <div>
            <h1 className="text-3xl font-semibold">Sign in</h1>
            <p className="mt-1.5 text-sm text-muted">Enter the console password to continue.</p>
          </div>
          <Field>
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
          </Field>
          {error ? (
            <p className="rounded-lg bg-signal-tint px-3 py-2 text-sm text-signal" role="alert">
              {error}
            </p>
          ) : null}
          <Button type="submit" disabled={pending}>
            {pending ? "Signing in" : "Sign in"}
          </Button>
        </form>
      </section>
    </main>
  );
}
