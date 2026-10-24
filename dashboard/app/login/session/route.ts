import { NextResponse } from "next/server";

import {
  clearSignInFailures,
  clientAddress,
  cookieIsSecure,
  postFromThisSite,
  recordSignInFailure,
  signInBlocked,
} from "@/lib/http";
import { issueSession, passwordsMatch, sessionCookieName, sessionMaxAge } from "@/lib/session";

function cookie(response: NextResponse, request: Request, value: string, maxAge: number) {
  response.cookies.set(sessionCookieName(), value, {
    httpOnly: true,
    sameSite: "lax",
    secure: cookieIsSecure(request),
    path: "/",
    maxAge,
  });
}

export async function POST(request: Request) {
  if (!postFromThisSite(request)) {
    return NextResponse.json({ message: "Sign-in must come from this site." }, { status: 403 });
  }
  const address = clientAddress(request);
  if (signInBlocked(address)) {
    return NextResponse.json({ message: "Too many sign-in attempts. Wait a few minutes." }, { status: 429 });
  }
  const password = process.env.DASHBOARD_PASSWORD ?? "";
  const secret = process.env.SESSION_SECRET ?? "";
  if (!password || !secret) {
    return NextResponse.json({ message: "Console sign-in is not configured." }, { status: 503 });
  }
  const body = (await request.json().catch(() => null)) as { password?: string } | null;
  if (!body?.password || !(await passwordsMatch(body.password, password, secret))) {
    recordSignInFailure(address);
    return NextResponse.json({ message: "That password is wrong." }, { status: 401 });
  }
  clearSignInFailures(address);
  const response = NextResponse.json({ ok: true });
  cookie(response, request, await issueSession(secret), sessionMaxAge());
  return response;
}

export async function DELETE(request: Request) {
  const response = NextResponse.json({ ok: true });
  cookie(response, request, "", 0);
  return response;
}
