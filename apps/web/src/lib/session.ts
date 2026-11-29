import {
  createHash,
  createHmac,
  randomBytes,
  timingSafeEqual,
} from "node:crypto";

export const SESSION_COOKIE = "heimdall_session";
export const CSRF_COOKIE = "heimdall_csrf";
const SESSION_TTL_SECONDS = 60 * 60 * 12;

function cookieValue(request: Request, name: string): string | null {
  const header = request.headers.get("cookie");
  if (!header) return null;
  for (const part of header.split(";")) {
    const [key, ...value] = part.trim().split("=");
    if (key !== name) continue;
    try {
      return decodeURIComponent(value.join("="));
    } catch {
      return null;
    }
  }
  return null;
}

function sameSecret(left: string, right: string): boolean {
  const leftDigest = createHash("sha256").update(left).digest();
  const rightDigest = createHash("sha256").update(right).digest();
  return timingSafeEqual(leftDigest, rightDigest);
}

export function authConfigurationReady(): boolean {
  const operatorSecret = process.env.HEIMDALL_OPERATOR_SECRET;
  const sessionSecret = process.env.HEIMDALL_SESSION_SECRET;
  const operatorToken = process.env.HEIMDALL_OPERATOR_TOKEN;
  return Boolean(
    operatorSecret &&
    operatorSecret.length >= 32 &&
    sessionSecret &&
    sessionSecret.length >= 32 &&
    operatorToken,
  );
}

export function isSameOrigin(request: Request): boolean {
  const origin = request.headers.get("origin");
  if (!origin) return false;
  try {
    const source = new URL(origin);
    const target = new URL(request.url);
    const host = request.headers.get("host");
    return (
      source.origin === target.origin ||
      (host !== null && source.host === host && source.protocol === target.protocol)
    );
  } catch {
    return false;
  }
}

export function hasValidSession(request: Request): boolean {
  const token = cookieValue(request, SESSION_COOKIE);
  const secret = process.env.HEIMDALL_SESSION_SECRET;
  if (!token || !secret || secret.length < 32) return false;
  const [expiresAt, nonce, signature, ...extra] = token.split(".");
  if (!expiresAt || !nonce || !signature || extra.length > 0) return false;
  if (
    !/^\d+$/.test(expiresAt) ||
    Number(expiresAt) < Math.floor(Date.now() / 1000)
  )
    return false;
  const payload = `${expiresAt}.${nonce}`;
  const expected = createHmac("sha256", secret)
    .update(payload)
    .digest("base64url");
  return sameSecret(signature, expected);
}

export function csrfIsValid(request: Request): boolean {
  const cookie = cookieValue(request, CSRF_COOKIE);
  const header = request.headers.get("x-csrf-token");
  return Boolean(cookie && header && sameSecret(cookie, header));
}

function cookie(
  name: string,
  value: string,
  options: { httpOnly: boolean; maxAge: number },
): string {
  const secure = process.env.NODE_ENV === "production" ? "; Secure" : "";
  const httpOnly = options.httpOnly ? "; HttpOnly" : "";
  return `${name}=${encodeURIComponent(value)}; Path=/; SameSite=Strict; Max-Age=${options.maxAge}${httpOnly}${secure}`;
}

export function createSessionCookies(): { session: string; csrf: string } {
  const expiresAt = Math.floor(Date.now() / 1000) + SESSION_TTL_SECONDS;
  const payload = `${expiresAt}.${randomBytes(24).toString("base64url")}`;
  const secret = process.env.HEIMDALL_SESSION_SECRET;
  if (!secret) throw new Error("Session secret is not configured.");
  const signature = createHmac("sha256", secret)
    .update(payload)
    .digest("base64url");
  const csrf = randomBytes(32).toString("base64url");
  return {
    session: cookie(SESSION_COOKIE, `${payload}.${signature}`, {
      httpOnly: true,
      maxAge: SESSION_TTL_SECONDS,
    }),
    csrf: cookie(CSRF_COOKIE, csrf, {
      httpOnly: false,
      maxAge: SESSION_TTL_SECONDS,
    }),
  };
}

export function clearSessionCookies(): string[] {
  const secure = process.env.NODE_ENV === "production" ? "; Secure" : "";
  return [
    `${SESSION_COOKIE}=; Path=/; SameSite=Strict; Max-Age=0; HttpOnly${secure}`,
    `${CSRF_COOKIE}=; Path=/; SameSite=Strict; Max-Age=0${secure}`,
  ];
}

export function verifyOperatorSecret(value: unknown): boolean {
  const configured = process.env.HEIMDALL_OPERATOR_SECRET;
  return (
    typeof value === "string" &&
    Boolean(configured) &&
    sameSecret(value, configured ?? "")
  );
}

export function readCookie(request: Request, name: string): string | null {
  return cookieValue(request, name);
}
