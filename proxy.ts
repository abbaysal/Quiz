// Password protection for the whole site (pages AND /api/* routes).
//
// In Next.js 16 the "middleware" file convention was renamed "proxy":
// this file is the Next.js middleware. It runs on the server before every
// request. If the httpOnly cookie set by /auth/login is missing or wrong,
// pages are redirected to /login and API calls get a 401.
//
// The cookie holds HMAC-SHA256("quiz-analytics-session-v1", key = APP_PASSWORD):
// it proves the visitor knew the password without storing the password itself.
// The Python API checks the same cookie again (defence in depth).
import { timingSafeEqual } from "node:crypto";
import { NextResponse, type NextRequest } from "next/server";
import { AUTH_COOKIE, sessionToken } from "@/lib/auth";

function isValid(token: string | undefined, password: string): boolean {
  if (!token) return false;
  const expected = Buffer.from(sessionToken(password));
  const given = Buffer.from(token);
  return given.length === expected.length && timingSafeEqual(given, expected);
}

export function proxy(request: NextRequest) {
  const password = process.env.APP_PASSWORD ?? "";
  if (!password && !process.env.VERCEL) {
    return NextResponse.next(); // local development without a password
  }
  if (password && isValid(request.cookies.get(AUTH_COOKIE)?.value, password)) {
    return NextResponse.next();
  }
  if (request.nextUrl.pathname.startsWith("/api/")) {
    return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  }
  const login = new URL("/login", request.url);
  login.searchParams.set("next", request.nextUrl.pathname);
  return NextResponse.redirect(login);
}

export const config = {
  // Everything except the login page, the login/logout routes, the public
  // health check and Next.js static files.
  matcher: ["/((?!login|auth/|api/health|_next/static|_next/image|favicon.ico).*)"],
};
