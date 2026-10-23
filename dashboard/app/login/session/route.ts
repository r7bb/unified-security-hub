import { NextResponse } from "next/server";

import { issueSession, passwordsMatch, sessionCookieName, sessionMaxAge } from "@/lib/session";

export async function POST(request: Request) {
  const password = process.env.DASHBOARD_PASSWORD ?? "";
  const secret = process.env.SESSION_SECRET ?? "";
  if (!password || !secret) {
    return NextResponse.json({ message: "Console sign-in is not configured." }, { status: 503 });
  }
  const body = (await request.json().catch(() => null)) as { password?: string } | null;
  if (!body?.password || !passwordsMatch(body.password, password)) {
    return NextResponse.json({ message: "That password is wrong." }, { status: 401 });
  }
  const response = NextResponse.json({ ok: true });
  response.cookies.set(sessionCookieName(), await issueSession(secret), {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: sessionMaxAge(),
  });
  return response;
}

export async function DELETE() {
  const response = NextResponse.json({ ok: true });
  response.cookies.set(sessionCookieName(), "", { httpOnly: true, path: "/", maxAge: 0 });
  return response;
}
