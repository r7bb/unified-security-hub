"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";

export type SavedTarget = {
  id: string;
  baseUrl: string;
  owner: string;
  verified: boolean;
};

type Targets = {
  targets: SavedTarget[];
  save: (target: SavedTarget) => void;
  markVerified: (id: string) => void;
  remove: (id: string) => void;
};

// The API has no list endpoint for targets yet, so this browser remembers the ones it registered.
// Only ids and URLs are stored; the verification token is never kept.
export const useTargets = create<Targets>()(
  persist(
    (set) => ({
      targets: [],
      save: (target) =>
        set((state) => ({ targets: [target, ...state.targets.filter((item) => item.id !== target.id)] })),
      markVerified: (id) =>
        set((state) => ({
          targets: state.targets.map((item) => (item.id === id ? { ...item, verified: true } : item)),
        })),
      remove: (id) => set((state) => ({ targets: state.targets.filter((item) => item.id !== id) })),
    }),
    { name: "ush-targets" },
  ),
);
