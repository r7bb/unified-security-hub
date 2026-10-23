import { cn } from "@/lib/utils";

const tones: Record<string, string> = {
  HIGH: "bg-[#F8E8E6] text-signal",
  CRITICAL: "bg-[#F8E8E6] text-signal",
  NEW: "bg-[#F8E8E6] text-signal",
  REGRESSED: "bg-[#F8E8E6] text-signal",
  OPEN: "bg-[#E5F0F2] text-tide",
  QUEUED: "bg-[#E5F0F2] text-tide",
  RUNNING: "bg-[#E5F0F2] text-tide",
  FIXED: "bg-[#E5F3EB] text-moss",
  COMPLETED: "bg-[#E5F3EB] text-moss",
  SUPPRESSED: "bg-paper text-muted",
  FAILED: "bg-[#F8E8E6] text-signal",
};

export function Badge({ value }: { value: string }) {
  return (
    <span className={cn("inline-flex rounded px-1.5 py-0.5 text-xs font-medium", tones[value] ?? "bg-paper text-ink")}>
      {value}
    </span>
  );
}
