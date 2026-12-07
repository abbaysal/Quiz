// POST /auth/login: check the password server-side and set the httpOnly cookie.
// (Not under /api/, because /api/* is routed to the Python backend.)
import { timingSafeEqual } from "node:crypto";
import { NextResponse } from "next/server";
import { AUTH_COOKIE, sessionToken } from "@/lib/auth";

export async function POST(request: Request) {
  const password = process.env.APP_PASSWORD ?? "";
  const form = await request.formData();
  const given = String(form.get("password") ?? "");
  const next = String(form.get("next") ?? "/overview");
  const target = next.startsWith("/") && !next.startsWith("//") ? next : "/overview";

  const ok =
    password.length > 0 &&
    given.length === password.length &&
    timingSafeEqual(Buffer.from(given), Buffer.from(password));
  if (!ok) {
    // Small delay against password guessing.
    await new Promise((r) => setTimeout(r, 800));
    return NextResponse.redirect(new URL(`/login?error=1&next=${encodeURIComponent(target)}`, request.url), 303);
  }
  const response = NextResponse.redirect(new URL(target, request.url), 303);
  response.cookies.set(AUTH_COOKIE, sessionToken(password), {
    httpOnly: true, // not readable by JavaScript in the page
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: 60 * 60 * 24 * 30, // 30 days
  });
  return response;
}
