const FAILURE_WINDOW_MS = 10 * 60 * 1000;
const MAX_FAILURES = 8;

const failures = new Map<string, { count: number; resetAt: number }>();

export function clientAddress(request: Request) {
  const forwarded = request.headers.get("x-forwarded-for");
  // The single trusted ALB appends the client IP after any supplied forwarding entries.
  // Production ingress must stay restricted to the ALB; see dashboard/README.md.
  if (forwarded) return forwarded.split(",").at(-1)?.trim() || "unknown";
  return "unknown";
}

export function signInBlocked(address: string, now = Date.now()) {
  const entry = failures.get(address);
  if (!entry || entry.resetAt <= now) return false;
  return entry.count >= MAX_FAILURES;
}

export function recordSignInFailure(address: string, now = Date.now()) {
  const entry = failures.get(address);
  if (!entry || entry.resetAt <= now) {
    failures.set(address, { count: 1, resetAt: now + FAILURE_WINDOW_MS });
    return;
  }
  entry.count += 1;
}

export function clearSignInFailures(address: string) {
  failures.delete(address);
}

export function cookieIsSecure(request: Request) {
  const forwarded = request.headers.get("x-forwarded-proto")?.split(",")[0]?.trim().toLowerCase();
  if (forwarded) return forwarded === "https";
  return new URL(request.url).protocol === "https:";
}

export function postFromThisSite(request: Request) {
  const contentType = request.headers.get("content-type") ?? "";
  if (!contentType.toLowerCase().startsWith("application/json")) return false;
  const origin = request.headers.get("origin");
  const host = request.headers.get("x-forwarded-host") ?? request.headers.get("host");
  if (!origin || !host) return false;
  const proto =
    request.headers.get("x-forwarded-proto")?.split(",")[0]?.trim() ||
    new URL(request.url).protocol.replace(":", "");
  return origin === `${proto}://${host}`;
}
