import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { sessionCookieName, sessionIsValid } from "@/lib/session";

type Context = { params: Promise<{ path: string[] }> };

async function authorized() {
  const token = (await cookies()).get(sessionCookieName())?.value;
  return sessionIsValid(token, process.env.SESSION_SECRET);
}

function targetUrl(path: string[], request: Request) {
  const base = process.env.API_BASE_URL?.replace(/\/$/, "");
  if (!base) return null;
  if (path.some((part) => part === "" || part === "." || part === ".." || part.includes("\\"))) return null;
  const incoming = new URL(request.url);
  const target = new URL(`${base}/api/${path.join("/")}`);
  target.search = incoming.search;
  return target;
}

async function proxy(request: Request, context: Context) {
  if (!(await authorized())) {
    return NextResponse.json({ message: "Sign in required." }, { status: 401 });
  }
  const { path } = await context.params;
  const target = targetUrl(path, request);
  if (!target) return NextResponse.json({ message: "API base URL is not configured." }, { status: 503 });

  const headers = new Headers();
  if (process.env.API_KEY) headers.set("X-API-Key", process.env.API_KEY);
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  const upstream = await fetch(target, {
    method: request.method,
    headers,
    body: hasBody ? await request.text() : undefined,
    cache: "no-store",
  });
  const text = await upstream.text();
  return new NextResponse(text, {
    status: upstream.status,
    headers: { "content-type": upstream.headers.get("content-type") || "application/json" },
  });
}

export const GET = proxy;
export const POST = proxy;
