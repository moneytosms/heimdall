import { describe, expect, it } from "vitest";
import { readBoundedBody } from "@/lib/http";

function streamingRequest(chunks: string[], headers?: HeadersInit) {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks)
        controller.enqueue(new TextEncoder().encode(chunk));
      controller.close();
    },
  });
  return new Request("http://heimdall.test/api/v1/agents", {
    method: "POST",
    headers,
    body,
    duplex: "half",
  } as RequestInit & { duplex: "half" });
}

describe("bounded request bodies", () => {
  it("assembles a small streamed body", async () => {
    const result = await readBoundedBody(
      streamingRequest(['{"name":', '"A"}']),
      32,
    );
    expect(result.ok).toBe(true);
    if (result.ok)
      expect(new TextDecoder().decode(result.body)).toBe('{"name":"A"}');
  });

  it("rejects by declared length before reading the stream", async () => {
    const result = await readBoundedBody(
      streamingRequest(["x"], { "content-length": "9" }),
      8,
    );
    expect(result).toEqual({ ok: false, reason: "too_large" });
  });

  it("rejects a streamed body as soon as its accumulated size exceeds the cap", async () => {
    const result = await readBoundedBody(
      streamingRequest(["12345", "67890"]),
      8,
    );
    expect(result).toEqual({ ok: false, reason: "too_large" });
  });

  it("rejects malformed content length", async () => {
    const result = await readBoundedBody(
      streamingRequest(["{}"], { "content-length": "unknown" }),
      8,
    );
    expect(result).toEqual({ ok: false, reason: "invalid_length" });
  });
});
