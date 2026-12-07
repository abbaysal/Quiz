// Shared by proxy.ts and the /auth routes (server-side only).
import { createHmac } from "node:crypto";

export const AUTH_COOKIE = "quiz_auth";

// HMAC-SHA256 of a fixed message, keyed by APP_PASSWORD. The Python API
// computes the same value (api/index.py, expected_token).
export function sessionToken(password: string): string {
  return createHmac("sha256", password).update("quiz-analytics-session-v1").digest("hex");
}
