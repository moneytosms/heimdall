import { NextResponse } from "next/server";
import {
  authConfigurationReady,
  clearSessionCookies,
  createSessionCookies,
  csrfIsValid,
  hasValidSession,
  isSameOrigin,
  verifyOperatorSecret,
} from "@/lib/session";

export const runtime = "nodejs";

const failedLogins: number[] = [];

function errorResponse(status: number, code: string, message: string) {
  return NextResponse.json(
    { error: { code, message, details: {} } },
    { status },
  );
}

function loginIsRateLimited(): boolean {
  const now = Date.now();
  while (failedLogins.length && failedLogins[0] < now - 60_000)
    failedLogins.shift();
  return failedLogins.length >= 5;
}

export async function GET(request: Request) {
  return NextResponse.json({
    authenticated: hasValidSession(request),
    configured: authConfigurationReady(),
  });
}

export async function POST(request: Request) {
  if (!isSameOrigin(request))
    return errorResponse(
      403,
      "origin_rejected",
      "Sign-in must come from this Heimdall origin.",
    );
  if (!authConfigurationReady())
    return errorResponse(
      503,
      "auth_not_configured",
      "Operator sign-in is not configured on this server.",
    );
  if (loginIsRateLimited())
    return errorResponse(
      429,
      "login_rate_limited",
      "Too many sign-in attempts. Wait a minute and try again.",
    );

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return errorResponse(
      400,
      "invalid_request",
      "Expected a JSON sign-in request.",
    );
  }

  const secret =
    typeof body === "object" && body !== null && "secret" in body
      ? (body as { secret?: unknown }).secret
      : undefined;
  if (!verifyOperatorSecret(secret)) {
    failedLogins.push(Date.now());
    return errorResponse(
      401,
      "invalid_credentials",
      "The operator secret was not accepted.",
    );
  }

  failedLogins.length = 0;
  const response = NextResponse.json({ authenticated: true });
  const cookies = createSessionCookies();
  response.headers.append("Set-Cookie", cookies.session);
  response.headers.append("Set-Cookie", cookies.csrf);
  return response;
}

export async function DELETE(request: Request) {
  if (!hasValidSession(request))
    return errorResponse(
      401,
      "authentication_required",
      "Sign in to continue.",
    );
  if (!isSameOrigin(request) || !csrfIsValid(request))
    return errorResponse(
      403,
      "csrf_rejected",
      "The sign-out request could not be verified.",
    );
  const response = NextResponse.json({ authenticated: false });
  for (const value of clearSessionCookies())
    response.headers.append("Set-Cookie", value);
  return response;
}
