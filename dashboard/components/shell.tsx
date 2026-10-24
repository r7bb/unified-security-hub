"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { Input } from "@/components/ui/input";
import { useSelection } from "@/stores/selection";

const links = [
  { href: "/scans", label: "Scans" },
  { href: "/findings", label: "Findings" },
  { href: "/targets", label: "Targets" },
];

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const project = useSelection((state) => state.project);
  const branch = useSelection((state) => state.branch);
  const setProject = useSelection((state) => state.setProject);
  const setBranch = useSelection((state) => state.setBranch);

  return (
    <div className="min-h-screen md:grid md:grid-cols-[13rem_1fr]">
      <aside className="flex items-center justify-between gap-4 bg-ink px-4 py-3 text-foam md:flex-col md:items-stretch md:justify-start md:px-3 md:py-6">
        <Link href="/scans" className="font-semibold tracking-tight">
          Unified Security Hub
        </Link>
        <nav className="flex gap-1 md:mt-8 md:flex-col">
          {links.map((link) => {
            const active = pathname === link.href;
            return (
              <Link
                key={link.href}
                href={link.href}
                className={active ? "rounded-md bg-white/10 px-3 py-2" : "rounded-md px-3 py-2 text-[#C5D2D6]"}
                aria-current={active ? "page" : undefined}
              >
                {link.label}
              </Link>
            );
          })}
        </nav>
      </aside>
      <div className="min-w-0">
        <header className="flex flex-wrap items-end gap-3 border-b border-line bg-foam px-4 py-3 md:px-6">
          <label className="grid gap-1 text-sm">
            Project
            <Input
              value={project}
              onChange={(event) => setProject(event.target.value)}
              placeholder="owner/repo"
              className="w-56"
            />
          </label>
          <label className="grid gap-1 text-sm">
            Branch
            <Input value={branch} onChange={(event) => setBranch(event.target.value)} className="w-40" />
          </label>
          <button
            type="button"
            className="ml-auto text-sm text-muted"
            onClick={async () => {
              await fetch("/login/session", { method: "DELETE" });
              router.push("/login");
              router.refresh();
            }}
          >
            Sign out
          </button>
        </header>
        <main className="mx-auto w-full max-w-console px-4 py-6 md:px-6">{children}</main>
      </div>
    </div>
  );
}
