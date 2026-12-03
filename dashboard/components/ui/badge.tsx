import { cn } from "@/lib/utils";

type Tone = { chip: string; dot: string; live?: boolean };

const tones: Record<string, Tone> = {
  CRITICAL: { chip: "bg-sev-critical/10 text-sev-critical", dot: "bg-sev-critical" },
  HIGH: { chip: "bg-sev-high/10 text-sev-high", dot: "bg-sev-high" },
  MEDIUM: { chip: "bg-sev-medium/10 text-[#8A5A0E]", dot: "bg-sev-medium" },
  LOW: { chip: "bg-sev-low/10 text-sev-low", dot: "bg-sev-low" },
  INFO: { chip: "bg-sev-info/10 text-muted", dot: "bg-sev-info" },
  NEW: { chip: "bg-signal-tint text-signal", dot: "bg-signal" },
  REGRESSED: { chip: "bg-signal-tint text-signal", dot: "bg-signal" },
  FAILED: { chip: "bg-signal-tint text-signal", dot: "bg-signal" },
  OPEN: { chip: "bg-tide-tint text-tide", dot: "bg-tide" },
  QUEUED: { chip: "bg-tide-tint text-tide", dot: "bg-tide" },
  STARTING: { chip: "bg-tide-tint text-tide", dot: "bg-tide", live: true },
  RUNNING: { chip: "bg-tide-tint text-tide", dot: "bg-tide", live: true },
  FIXED: { chip: "bg-moss-tint text-moss", dot: "bg-moss" },
  COMPLETED: { chip: "bg-moss-tint text-moss", dot: "bg-moss" },
  SUPPRESSED: { chip: "bg-canvas text-muted", dot: "bg-muted" },
};

const fallback: Tone = { chip: "bg-canvas text-ink", dot: "bg-muted" };

export function Badge({ value, label }: { value: string; label?: string }) {
  const tone = tones[value] ?? fallback;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium capitalize",
        tone.chip,
      )}
    >
      <span className={cn("h-1.5 w-1.5 rounded-full", tone.dot, tone.live && "animate-pulse")} aria-hidden />
      {label ?? value.toLowerCase()}
    </span>
  );
}

export const severityColor: Record<string, string> = {
  CRITICAL: "bg-sev-critical",
  HIGH: "bg-sev-high",
  MEDIUM: "bg-sev-medium",
  LOW: "bg-sev-low",
  INFO: "bg-sev-info",
};
