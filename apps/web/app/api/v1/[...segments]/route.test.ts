import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { POST } from "./route";
import { createSessionCookies } from "@/lib/session";

function sessionRequest(headers: HeadersInit = {}) {
  const cookies = createSessionCookies();
  const values = [cookies.session, cookies.csrf].map(
    (value) => value.split(";")[0],
  );
  const requestHeaders = new Headers({
    origin: "http://heimdall.test",
    cookie: values.join("; "),
    "x-csrf-token": decodeURIComponent(values[1].split("=")[1]),
    "content-type": "application/json",
  });
  new Headers(headers).forEach((value, key) => requestHeaders.set(key, value));
  return new Request("http://heimdall.test/api/v1/agents", {
    method: "POST",
    headers: requestHeaders,
    body: JSON.stringify({ enabled: true }),
  });
}

describe("operator API proxy", () => {
  beforeEach(() => {
    vi.stubEnv("HEIMDALL_API_ORIGIN", "http://api.test:8002");
    vi.stubEnv("HEIMDALL_OPERATOR_TOKEN", "unit-test-server-token");
    vi.stubEnv(
      "HEIMDALL_SESSION_SECRET",
      "unit-test-session-secret-0123456789",
    );
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("requires an operator session before forwarding", async () => {
    const upstream = vi.fn();
    vi.stubGlobal("fetch", upstream);

    const response = await POST(
      new Request("http://heimdall.test/api/v1/agents", {
        method: "POST",
        body: "{}",
      }),
      { params: Promise.resolve({ segments: ["agents"] }) },
    );

    expect(response.status).toBe(401);
    expect(upstream).not.toHaveBeenCalled();
  });

  it("requires the CSRF token and injects the server token on writes", async () => {
    const upstream = vi.fn(async (_input: URL, init?: RequestInit) => {
      expect(new Headers(init?.headers).get("authorization")).toBe(
        "Bearer unit-test-server-token",
      );
      expect(new Headers(init?.headers).get("idempotency-key")).toBe(
        "request-key",
      );
      return Response.json({ id: "saved" }, { status: 201 });
    });
    vi.stubGlobal("fetch", upstream);

    const rejected = await POST(sessionRequest({ "x-csrf-token": "wrong" }), {
      params: Promise.resolve({ segments: ["agents"] }),
    });
    expect(rejected.status).toBe(403);
    expect(upstream).not.toHaveBeenCalled();

    const request = sessionRequest({
      "idempotency-key": "request-key",
      authorization: "Bearer browser-supplied-token",
    });
    const response = await POST(request, {
      params: Promise.resolve({ segments: ["agents"] }),
    });

    expect(response.status).toBe(201);
    expect(await response.json()).toEqual({ id: "saved" });
    expect(upstream).toHaveBeenCalledOnce();
    expect(upstream.mock.calls[0][0].toString()).toBe(
      "http://api.test:8002/api/v1/agents",
    );
  });

  it("stops an oversized streamed write before contacting the backend", async () => {
    const upstream = vi.fn();
    vi.stubGlobal("fetch", upstream);
    const headers = new Headers(sessionRequest().headers);
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new Uint8Array(600_000));
        controller.enqueue(new Uint8Array(600_000));
        controller.close();
      },
    });
    const request = new Request("http://heimdall.test/api/v1/agents", {
      method: "POST",
      headers,
      body,
      duplex: "half",
    } as RequestInit & { duplex: "half" });

    const response = await POST(request, {
      params: Promise.resolve({ segments: ["agents"] }),
    });

    expect(response.status).toBe(413);
    expect(upstream).not.toHaveBeenCalled();
  });
});
