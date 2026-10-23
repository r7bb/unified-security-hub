import { NextResponse, type NextRequest } from "next/server";

import { sessionCookieName, sessionIsValid } from "@/lib/session";

export async function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  if (pathname.startsWith("/login") || pathname.startsWith("/healthz")) return NextResponse.next();
  const token = request.cookies.get(sessionCookieName())?.value;
  const valid = await sessionIsValid(token, process.env.SESSION_SECRET);
  if (valid) return NextResponse.next();
  if (pathname.startsWith("/bff")) {
    return NextResponse.json({ message: "Sign in required." }, { status: 401 });
  }
  const login = new URL("/login", request.url);
  return NextResponse.redirect(login);
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
