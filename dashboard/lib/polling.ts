const END_STATES = new Set(["COMPLETED", "FAILED"]);

export function isEndState(status: string) {
  return END_STATES.has(status);
}

// D20: poll every 3 s, then 10 s, then 30 s, and stop once every job has ended.
export function pollInterval(statuses: string[] | undefined, updates: number): number | false {
  if (!statuses || statuses.length === 0 || statuses.every(isEndState)) return false;
  if (updates < 10) return 3_000;
  if (updates < 20) return 10_000;
  return 30_000;
}
