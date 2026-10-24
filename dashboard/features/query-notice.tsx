"use client";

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
  if (isLoading) return <p className="text-sm text-muted">Loading.</p>;
  if (error instanceof HubError) {
    return (
      <p className="text-sm text-signal" role="alert">
        {error.message}. Check that the API is running and this project has been scanned.
      </p>
    );
  }
  if (error) {
    return (
      <p className="text-sm text-signal" role="alert">
        The request failed.
      </p>
    );
  }
  if (empty) return <p className="text-sm text-muted">{emptyText}</p>;
  return null;
}
