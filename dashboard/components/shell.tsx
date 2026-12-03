"use client";

import { Bug, Crosshair, GitBranch, FolderGit2, LogOut, ScanSearch, ShieldCheck, TrendingUp } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { Combobox } from "@/components/ui/combobox";
import { useProjects } from "@/features/catalog/queries";
import { branchOptions, projectOptions } from "@/lib/options";
import { cn } from "@/lib/utils";
import { useSelection } from "@/stores/selection";

const links = [
  { href: "/scans", label: "Scans", icon: ScanSearch },
  { href: "/findings", label: "Findings", icon: Bug },
  { href: "/trends", label: "Trends", icon: TrendingUp },
  { href: "/targets", label: "Targets", icon: Crosshair },
];

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const project = useSelection((state) => state.project);
  const branch = useSelection((state) => state.branch);
  const setProject = useSelection((state) => state.setProject);
  const setBranch = useSelection((state) => state.setBranch);
  const recentProjects = useSelection((state) => state.recentProjects);
  const recentBranches = useSelection((state) => state.recentBranches);
  const projects = useProjects();

  return (
    <div className="min-h-screen md:grid md:grid-cols-[15rem_1fr]">
      <aside className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 bg-ink px-4 py-3 text-white md:sticky md:top-0 md:h-screen md:flex-col md:flex-nowrap md:items-stretch md:justify-start md:px-4 md:py-6">
        <Link href="/scans" className="flex items-center gap-2.5">
          <span className="grid h-9 w-9 place-items-center rounded-lg bg-tide">
            <ShieldCheck className="h-5 w-5" aria-hidden />
          </span>
          <span className="font-display text-base font-semibold leading-tight">
            Unified
            <br />
            Security Hub
          </span>
        </Link>
        <nav className="flex flex-wrap gap-1 md:mt-10 md:flex-col" aria-label="Console">
          {links.map((link) => {
            const active = pathname === link.href;
            const Icon = link.icon;
            return (
              <Link
                key={link.href}
                href={link.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                  active ? "bg-white/12 text-white" : "text-[#AFC3CA] hover:bg-white/6 hover:text-white",
                )}
              >
                <Icon className={cn("h-4 w-4", active && "text-[#7FC4CF]")} aria-hidden />
                {link.label}
              </Link>
            );
          })}
        </nav>
        <button
          type="button"
          className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-[#AFC3CA] transition-colors hover:bg-white/6 hover:text-white md:mt-auto"
          onClick={async () => {
            await fetch("/login/session", { method: "DELETE" });
            router.push("/login");
            router.refresh();
          }}
        >
          <LogOut className="h-4 w-4" aria-hidden />
          Sign out
        </button>
      </aside>
      <div className="min-w-0">
        <header className="sticky top-0 z-10 flex flex-wrap items-center gap-3 border-b border-line bg-surface/90 px-4 py-3 backdrop-blur md:px-8">
          <span className="text-sm font-medium text-muted">Showing</span>
          <Combobox
            label="Project"
            value={project}
            onChange={setProject}
            options={projectOptions(projects.data, recentProjects)}
            placeholder="owner/repo"
            icon={<FolderGit2 className="h-4 w-4" aria-hidden />}
            className="w-60"
          />
          <Combobox
            label="Branch"
            value={branch}
            onChange={setBranch}
            options={branchOptions(projects.data, project, recentBranches)}
            icon={<GitBranch className="h-4 w-4" aria-hidden />}
            className="w-44"
          />
        </header>
        <main className="mx-auto w-full max-w-console px-4 py-8 md:px-8">{children}</main>
      </div>
    </div>
  );
}
