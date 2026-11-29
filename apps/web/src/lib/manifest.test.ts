import releaseControl from "../../../../contracts/fixtures/release-control.json";
import { describe, expect, it } from "vitest";
import { parseReleaseManifest } from "@/lib/manifest";

describe("release manifest editor validation", () => {
  it("accepts the shared manifest fixture for its registered agent", () => {
    expect(
      parseReleaseManifest(JSON.stringify(releaseControl), "support-agent"),
    ).toEqual({ manifest: releaseControl, error: null });
  });

  it("rejects malformed JSON, extra fields, and a different agent slug", () => {
    expect(parseReleaseManifest("{", "support-agent").error).toBe(
      "Enter valid JSON.",
    );
    expect(
      parseReleaseManifest(
        JSON.stringify({ ...releaseControl, extra: true }),
        "support-agent",
      ).error,
    ).toBe("Manifest must use the exact release schema fields.");
    expect(
      parseReleaseManifest(JSON.stringify(releaseControl), "other-agent").error,
    ).toContain("must match the registered agent");
  });

  it("rejects duplicate tool names and invalid numeric limits", () => {
    expect(
      parseReleaseManifest(
        JSON.stringify({ ...releaseControl, tools: ["lookup", "lookup"] }),
        "support-agent",
      ).error,
    ).toBe("Tool names must be unique.");
    expect(
      parseReleaseManifest(
        JSON.stringify({
          ...releaseControl,
          harness: { ...releaseControl.harness, max_steps: 0 },
        }),
        "support-agent",
      ).error,
    ).toBe("Each harness limit must be a positive integer.");
  });
});
