"use client";

import { AlertCircle } from "lucide-react";

import { HubError } from "@/lib/api/client";

export function QueryNotice({
  isLoading,
  error,
  empty,
  emptyText,
}: {
  isLoading: boolean;
  error: unknown;
  empty?: boolean;
  emptyText?: string;
}) {
  if (isLoading) {
    return (
      <div className="grid gap-2" role="status" aria-label="Loading">
        {[0, 1, 2].map((row) => (
          <div key={row} className="h-12 animate-pulse rounded-lg bg-line/60" />
        ))}
      </div>
    );
  }
  if (error) {
    const text =
      error instanceof HubError
        ? `${error.message}. Check that the API is running and this project has been scanned.`
        : "The request failed.";
    return (
      <div className="flex items-start gap-2.5 rounded-lg border border-signal/30 bg-signal-tint px-3.5 py-3 text-sm text-signal" role="alert">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
        {text}
      </div>
    );
  }
  if (empty) {
    return (
      <p className="rounded-lg border border-dashed border-line px-4 py-10 text-center text-sm text-muted">{emptyText}</p>
    );
  }
  return null;
}
