import { NextResponse } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type RouteContext = { params: Promise<{ segments: string[] }> };

export async function GET(request: Request, context: RouteContext) {
  const { segments } = await context.params;
  if (segments.length !== 1 || !["live", "ready"].includes(segments[0])) {
    return NextResponse.json(
      {
        error: {
          code: "not_found",
          message: "Health endpoint not found.",
          details: {},
        },
      },
      { status: 404 },
    );
  }

  const origin = process.env.HEIMDALL_API_ORIGIN ?? "http://127.0.0.1:8002";
  let target: URL;
  try {
    target = new URL(origin);
    if (
      !["http:", "https:"].includes(target.protocol) ||
      target.username ||
      target.password
    )
      throw new Error("Invalid API origin");
    target.pathname = `/health/${segments[0]}`;
    target.search = "";
  } catch {
    return NextResponse.json(
      {
        error: {
          code: "api_origin_invalid",
          message: "The backend API origin is not configured correctly.",
          details: {},
        },
      },
      { status: 503 },
    );
  }

  try {
    const upstream = await fetch(target, {
      headers: { Accept: "application/json" },
      cache: "no-store",
      redirect: "manual",
    });
    const headers = new Headers();
    const contentType = upstream.headers.get("content-type");
    if (contentType) headers.set("content-type", contentType);
    headers.set("cache-control", "no-store");
    return new Response(upstream.body, { status: upstream.status, headers });
  } catch {
    return NextResponse.json(
      {
        error: {
          code: "backend_unavailable",
          message: "The Heimdall API could not be reached.",
          details: {},
        },
      },
      { status: 503 },
    );
  }
}
