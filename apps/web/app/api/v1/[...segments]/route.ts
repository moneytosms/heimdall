import { NextResponse } from "next/server";
import { csrfIsValid, hasValidSession, isSameOrigin } from "@/lib/session";
import { readBoundedBody } from "@/lib/http";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type RouteContext = { params: Promise<{ segments: string[] }> };
const maxBodyBytes = 1024 * 1024;

function errorResponse(status: number, code: string, message: string) {
  return NextResponse.json(
    { error: { code, message, details: {} } },
    { status },
  );
}

async function proxy(request: Request, context: RouteContext) {
  if (!hasValidSession(request))
    return errorResponse(
      401,
      "authentication_required",
      "Sign in to continue.",
    );
  const method = request.method.toUpperCase();
  const mutating = method !== "GET" && method !== "HEAD";
  if (mutating && (!isSameOrigin(request) || !csrfIsValid(request))) {
    return errorResponse(
      403,
      "csrf_rejected",
      "This request could not be verified. Refresh and try again.",
    );
  }

  const token = process.env.HEIMDALL_OPERATOR_TOKEN;
  if (!token)
    return errorResponse(
      503,
      "operator_api_not_configured",
      "The server-side operator API token is not configured.",
    );

  const { segments } = await context.params;
  if (
    !segments.length ||
    !segments.every((segment) => /^[A-Za-z0-9_-]+$/.test(segment))
  ) {
    return errorResponse(400, "invalid_path", "The API path is invalid.");
  }

  let body: ArrayBuffer | undefined;
  if (mutating) {
    const bodyResult = await readBoundedBody(request, maxBodyBytes);
    if (!bodyResult.ok)
      return errorResponse(
        bodyResult.reason === "too_large" ? 413 : 400,
        bodyResult.reason === "too_large"
          ? "request_too_large"
          : "invalid_request",
        bodyResult.reason === "too_large"
          ? "The API request exceeds the 1 MB limit."
          : "The API request body could not be read.",
      );
    body = bodyResult.body;
  }

  const backendOrigin =
    process.env.HEIMDALL_API_ORIGIN ?? "http://127.0.0.1:8002";
  let target: URL;
  try {
    target = new URL(backendOrigin);
    if (
      !/[a-z]+:$/.test(target.protocol) ||
      !["http:", "https:"].includes(target.protocol) ||
      target.username ||
      target.password
    ) {
      throw new Error("Invalid API origin");
    }
  } catch {
    return errorResponse(
      503,
      "api_origin_invalid",
      "The backend API origin is not configured correctly.",
    );
  }
  target.pathname = `/api/v1/${segments.join("/")}`;
  target.search = new URL(request.url).search;

  const headers = new Headers({
    Accept: request.headers.get("accept") ?? "application/json",
    Authorization: `Bearer ${token}`,
  });
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("Content-Type", contentType);
  const idempotencyKey = request.headers.get("idempotency-key");
  if (idempotencyKey) headers.set("Idempotency-Key", idempotencyKey);

  try {
    const upstream = await fetch(target, {
      method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
    });
    const responseHeaders = new Headers();
    const upstreamType = upstream.headers.get("content-type");
    if (upstreamType) responseHeaders.set("content-type", upstreamType);
    responseHeaders.set("cache-control", "no-store");
    return new Response(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch {
    return errorResponse(
      503,
      "backend_unavailable",
      "The Heimdall API could not be reached.",
    );
  }
}

export async function GET(request: Request, context: RouteContext) {
  return proxy(request, context);
}

export async function POST(request: Request, context: RouteContext) {
  return proxy(request, context);
}

export async function PUT(request: Request, context: RouteContext) {
  return proxy(request, context);
}

export async function DELETE(request: Request, context: RouteContext) {
  return proxy(request, context);
}
