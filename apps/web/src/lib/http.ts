export type BoundedBodyResult =
  | { ok: true; body: ArrayBuffer | undefined }
  | { ok: false; reason: "too_large" | "invalid_length" | "unreadable" };

export async function readBoundedBody(
  request: Request,
  maxBytes: number,
): Promise<BoundedBodyResult> {
  const length = request.headers.get("content-length");
  if (length !== null) {
    if (!/^(0|[1-9]\d*)$/.test(length))
      return { ok: false, reason: "invalid_length" };
    if (BigInt(length) > BigInt(maxBytes))
      return { ok: false, reason: "too_large" };
  }

  const reader = request.body?.getReader();
  if (!reader) return { ok: true, body: undefined };

  const chunks: Uint8Array[] = [];
  let totalBytes = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      totalBytes += value.byteLength;
      if (totalBytes > maxBytes) {
        await reader.cancel().catch(() => undefined);
        return { ok: false, reason: "too_large" };
      }
      chunks.push(value);
    }
  } catch {
    return { ok: false, reason: "unreadable" };
  } finally {
    reader.releaseLock();
  }

  const body = new Uint8Array(totalBytes);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return { ok: true, body: body.buffer };
}
