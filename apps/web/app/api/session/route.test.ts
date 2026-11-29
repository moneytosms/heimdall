import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GET, POST } from "./route";

const operatorSecret = "unit-test-operator-secret-0123456789";

function signInRequest(body: BodyInit) {
  return new Request("http://heimdall.test/api/session", {
    method: "POST",
    headers: {
      origin: "http://heimdall.test",
      "content-type": "application/json",
    },
    body,
  });
}

describe("operator session route", () => {
  beforeEach(() => {
    vi.stubEnv("HEIMDALL_OPERATOR_SECRET", operatorSecret);
    vi.stubEnv(
      "HEIMDALL_SESSION_SECRET",
      "unit-test-session-secret-0123456789",
    );
    vi.stubEnv("HEIMDALL_OPERATOR_TOKEN", "unit-test-server-token");
  });

  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("does not report sign-in ready without the backend bearer token", async () => {
    vi.stubEnv("HEIMDALL_OPERATOR_TOKEN", "");
    const response = await GET(new Request("http://heimdall.test/api/session"));

    expect(await response.json()).toEqual({
      authenticated: false,
      configured: false,
    });
  });

  it("sets signed session and CSRF cookies without returning credentials", async () => {
    const response = await POST(
      signInRequest(JSON.stringify({ secret: operatorSecret })),
    );
    const cookies = response.headers.get("set-cookie") ?? "";

    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ authenticated: true });
    expect(cookies).toContain("heimdall_session=");
    expect(cookies).toContain("heimdall_csrf=");
    expect(cookies).toContain("HttpOnly");
    expect(cookies).not.toContain(operatorSecret);
  });

  it("rejects an oversized streamed sign-in body before JSON parsing", async () => {
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new Uint8Array(5_000));
        controller.enqueue(new Uint8Array(5_000));
        controller.close();
      },
    });
    const request = new Request("http://heimdall.test/api/session", {
      method: "POST",
      headers: {
        origin: "http://heimdall.test",
        "content-type": "application/json",
      },
      body,
      duplex: "half",
    } as RequestInit & { duplex: "half" });

    const response = await POST(request);
    const bodyJson = await response.json();

    expect(response.status).toBe(413);
    expect(bodyJson.error.code).toBe("request_too_large");
  });
  it("accepts sign-in when the browser origin matches the forwarded Host behind a container bind address", async () => {
    const response = await POST(
      new Request("http://0.0.0.0:3000/api/session", {
        method: "POST",
        headers: {
          origin: "http://localhost:3000",
          host: "localhost:3000",
          "content-type": "application/json",
        },
        body: JSON.stringify({ secret: operatorSecret }),
      }),
    );

    expect(response.status).not.toBe(403);
  });

  it("rejects sign-in from an origin that matches neither the URL nor the Host", async () => {
    const response = await POST(
      new Request("http://0.0.0.0:3000/api/session", {
        method: "POST",
        headers: {
          origin: "http://evil.test",
          host: "localhost:3000",
          "content-type": "application/json",
        },
        body: JSON.stringify({ secret: operatorSecret }),
      }),
    );

    expect(response.status).toBe(403);
  });
});
