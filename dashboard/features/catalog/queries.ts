"use client";

import { useQuery } from "@tanstack/react-query";

import { hub, type ProjectBranches, type TargetSummary } from "@/lib/api/client";

// The API caches both listings for 15 s and clears them on its own writes, so a shorter stale time gains nothing.
const LISTING_STALE_MS = 15_000;

export function useProjects() {
  return useQuery({
    queryKey: ["projects"],
    queryFn: () => hub<ProjectBranches[]>("/projects"),
    staleTime: LISTING_STALE_MS,
  });
}

export function useTargetList() {
  return useQuery({
    queryKey: ["targets"],
    queryFn: () => hub<TargetSummary[]>("/targets"),
    staleTime: LISTING_STALE_MS,
  });
}
