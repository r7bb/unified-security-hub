import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { postFromThisSite } from "@/lib/http";
import { sessionCookieName, sessionIsValid } from "@/lib/session";

type Context = { params: Promise<{ path: string[] }> };

const SEGMENT = /^[A-Za-z0-9_-]+$/;
const UPSTREAM_TIMEOUT_MS = 15_000;

async function authorized() {
  const token = (await cookies()).get(sessionCookieName())?.value;
  return sessionIsValid(token, process.env.SESSION_SECRET);
}

function targetUrl(path: string[], request: Request) {
  const base = process.env.API_BASE_URL?.replace(/\/$/, "");
  if (!base || path.length === 0 || path.some((part) => !SEGMENT.test(part))) return null;
  let api: URL;
  try {
    api = new URL(base);
  } catch {
    return null;
  }
  const incoming = new URL(request.url);
  const target = new URL(`/api/${path.map((part) => encodeURIComponent(part)).join("/")}`, api);
  if (target.origin !== api.origin || !target.pathname.startsWith("/api/")) return null;
  target.search = incoming.search;
  return target;
}

async function proxy(request: Request, context: Context) {
  if (request.method === "POST" && !postFromThisSite(request)) {
    return NextResponse.json({ message: "This action must come from the console." }, { status: 403 });
  }
  if (!(await authorized())) {
    return NextResponse.json({ message: "Sign in required." }, { status: 401 });
  }
  const { path } = await context.params;
  const target = targetUrl(path, request);
  if (!target) return NextResponse.json({ message: "That API path is not available." }, { status: 404 });

  const headers = new Headers();
  if (process.env.API_KEY) headers.set("X-API-Key", process.env.API_KEY);
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? await request.text() : undefined,
      cache: "no-store",
      signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
    });
    const text = await upstream.text();
    return new NextResponse(text, {
      status: upstream.status,
      headers: { "content-type": upstream.headers.get("content-type") || "application/json" },
    });
  } catch {
    return NextResponse.json({ message: "The API did not respond." }, { status: 502 });
  }
}

export const GET = proxy;
export const POST = proxy;
