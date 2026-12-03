const END_STATES = new Set(["COMPLETED", "FAILED"]);

// A job that never got its zip stays AWAITING_UPLOAD for good, so it must not keep the list polling.
const UPLOAD_GRACE_MS = 15 * 60_000;

export function isEndState(status: string) {
  return END_STATES.has(status);
}

type PolledJob = { status: string; created_at?: string };

function isLive(job: PolledJob, now: number) {
  if (isEndState(job.status)) return false;
  if (job.status !== "AWAITING_UPLOAD") return true;
  return now - jobTime(job, now) < UPLOAD_GRACE_MS;
}

function jobTime(job: PolledJob, now: number) {
  const time = job.created_at ? Date.parse(job.created_at) : Number.NaN;
  return Number.isNaN(time) ? now : time;
}

// D20: poll every 3 s for the first 30 s of the newest unfinished job, every 10 s until 130 s, then every 30 s.
// Stop once every job has ended. Keyed on the job's age, so a new scan starts again at 3 s.
export function pollInterval(jobs: PolledJob[] | undefined, now = Date.now()): number | false {
  const live = (jobs ?? []).filter((job) => isLive(job, now));
  if (live.length === 0) return false;
  const age = now - Math.max(...live.map((job) => jobTime(job, now)));
  if (age < 30_000) return 3_000;
  if (age < 130_000) return 10_000;
  return 30_000;
}
