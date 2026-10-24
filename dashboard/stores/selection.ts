"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";

type Selection = {
  project: string;
  branch: string;
  setProject: (project: string) => void;
  setBranch: (branch: string) => void;
};

export const useSelection = create<Selection>()(
  persist(
    (set) => ({
      project: "",
      branch: "main",
      setProject: (project) => set({ project }),
      setBranch: (branch) => set({ branch }),
    }),
    { name: "ush-selection" },
  ),
);
