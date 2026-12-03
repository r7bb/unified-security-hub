"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";

const RECENT_LIMIT = 8;

type Selection = {
  project: string;
  branch: string;
  requester: string;
  recentProjects: string[];
  recentBranches: string[];
  setProject: (project: string) => void;
  setBranch: (branch: string) => void;
  setRequester: (requester: string) => void;
  remember: (project: string, branch: string) => void;
};

function bump(list: string[] | undefined, value: string) {
  const clean = value.trim();
  if (!clean) return list ?? [];
  return [clean, ...(list ?? []).filter((item) => item !== clean)].slice(0, RECENT_LIMIT);
}

export const useSelection = create<Selection>()(
  persist(
    (set) => ({
      project: "",
      branch: "main",
      requester: "",
      recentProjects: [],
      recentBranches: [],
      setProject: (project) => set({ project }),
      setBranch: (branch) => set({ branch }),
      setRequester: (requester) => set({ requester }),
      remember: (project, branch) =>
        set((state) => ({
          recentProjects: bump(state.recentProjects, project),
          recentBranches: bump(state.recentBranches, branch),
        })),
    }),
    { name: "ush-selection" },
  ),
);
