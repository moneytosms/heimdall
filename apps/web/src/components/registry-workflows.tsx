"use client";

import { useRef, useState, type FormEvent } from "react";
import { CreateResult } from "@/components/create-result";
import { usePreviewMode } from "@/components/preview-context";
import { SectionCard, StateMessage } from "@/components/page";
import { contractFixtures } from "@/lib/fixtures";
import { createFixtures } from "@/lib/create-fixtures";
import {
  errorMessage,
  isRecord,
  requestJson,
  stableIdempotencyKey,
  type IdempotencySlot,
} from "@/lib/api";
import { parseReleaseManifest } from "@/lib/manifest";
import { useResource } from "@/components/resources";

function capabilityList(value: string): {
  items: string[];
  error: string | null;
} {
  const items = value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
  if (items.length > 100)
    return { items, error: "Enter at most 100 capabilities." };
  if (new Set(items).size !== items.length)
    return { items, error: "Capability names must be unique." };
  return { items, error: null };
}

export function AgentCreateForm() {
  const preview = usePreviewMode();
  const fixture = createFixtures.agentResponse;
  const [slug, setSlug] = useState(preview ? fixture.slug : "");
  const [name, setName] = useState(preview ? fixture.name : "");
  const [description, setDescription] = useState(
    preview ? fixture.description : "",
  );
  const [capabilityText, setCapabilityText] = useState(
    preview ? fixture.supported_capabilities.join(", ") : "",
  );
  const [result, setResult] = useState<unknown>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const createKey = useRef<IdempotencySlot["current"]>(null);
  const capabilities = capabilityList(capabilityText);
  const slugIsValid = /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug);

  async function createAgent(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (preview || !slugIsValid || !name.trim() || capabilities.error || busy)
      return;
    const request = {
      slug,
      name: name.trim(),
      ...(description.trim() ? { description: description.trim() } : {}),
      ...(capabilities.items.length
        ? { supported_capabilities: capabilities.items }
        : {}),
    };
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const created = await requestJson<unknown>("/api/v1/agents", {
        method: "POST",
        headers: {
          "Idempotency-Key": stableIdempotencyKey(
            createKey,
            JSON.stringify(request),
          ),
        },
        body: JSON.stringify(request),
      });
      setResult(created);
      createKey.current = null;
      setSlug("");
      setName("");
      setDescription("");
      setCapabilityText("");
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <SectionCard
        title="Register an agent"
        description="Create a registry record. This does not create a release, environment, or upstream experiment."
      >
        {preview && (
          <StateMessage kind="info" title="Fixture preview is read-only">
            Values come from the shared agent response fixture. No agent was
            created.
          </StateMessage>
        )}
        {error && (
          <div className="panel-content">
            <StateMessage kind="error" title="Agent was not created">
              {error}
            </StateMessage>
          </div>
        )}
        <form className="job-form" onSubmit={createAgent}>
          <div className="field-grid">
            <label className="field-label" htmlFor="agent-slug">
              Slug
              <input
                id="agent-slug"
                className="text-input"
                value={slug}
                onChange={(event) => {
                  setSlug(event.target.value.trim());
                  setResult(null);
                  setError(null);
                }}
                maxLength={100}
                pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
                autoComplete="off"
                required
              />
            </label>
            <label className="field-label" htmlFor="agent-name">
              Display name
              <input
                id="agent-name"
                className="text-input"
                value={name}
                onChange={(event) => {
                  setName(event.target.value);
                  setResult(null);
                  setError(null);
                }}
                required
              />
            </label>
          </div>
          <label className="field-label" htmlFor="agent-description">
            Description <span className="quiet-copy">optional</span>
            <textarea
              id="agent-description"
              className="text-area"
              value={description}
              onChange={(event) => {
                setDescription(event.target.value);
                setResult(null);
                setError(null);
              }}
              rows={2}
            />
          </label>
          <label className="field-label" htmlFor="agent-capabilities">
            Supported capabilities <span className="quiet-copy">optional</span>
            <textarea
              id="agent-capabilities"
              className="text-area"
              value={capabilityText}
              onChange={(event) => {
                setCapabilityText(event.target.value);
                setResult(null);
                setError(null);
              }}
              rows={2}
              aria-describedby="agent-capability-help"
            />
          </label>
          <div id="agent-capability-help" className="form-hint">
            Separate names with commas. The API accepts at most 100 unique
            capability names.
          </div>
          {capabilities.error && (
            <StateMessage kind="error" title="Capability list is invalid">
              {capabilities.error}
            </StateMessage>
          )}
          <div className="form-footer">
            <span className="quiet-copy">
              Registration is a local metadata write through the operator API.
            </span>
            <button
              className="button button-primary"
              type="submit"
              disabled={
                preview ||
                busy ||
                !slugIsValid ||
                !name.trim() ||
                Boolean(capabilities.error)
              }
            >
              {busy ? "Creating…" : "Register agent"}
            </button>
          </div>
        </form>
      </SectionCard>
      {preview ? (
        <CreateResult
          title="Agent response fixture"
          value={fixture}
          preview
          hrefFor={(id) => `/agents/${encodeURIComponent(id)}?preview=fixtures`}
        />
      ) : result !== null ? (
        <CreateResult
          title="Registered agent"
          value={result}
          hrefFor={(id) => `/agents/${encodeURIComponent(id)}`}
        />
      ) : null}
    </>
  );
}

export function ReleaseCreateForm({ agentId }: { agentId: string }) {
  const preview = usePreviewMode();
  const agentFixture =
    createFixtures.agentDetail.id === agentId
      ? createFixtures.agentDetail
      : undefined;
  const agent = useResource(
    `/api/v1/agents/${encodeURIComponent(agentId)}`,
    agentFixture,
  );
  const agentSlug =
    agent.status === "ready" &&
    isRecord(agent.data) &&
    typeof agent.data.slug === "string"
      ? agent.data.slug
      : "";
  const [manifestText, setManifestText] = useState("");
  const [edited, setEdited] = useState(false);
  const [result, setResult] = useState<unknown>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const createKey = useRef<IdempotencySlot["current"]>(null);
  const editorText =
    edited || !agentSlug
      ? manifestText
      : JSON.stringify(
          { ...contractFixtures.releaseControl, agent_slug: agentSlug },
          null,
          2,
        );
  const parsed = parseReleaseManifest(editorText, agentSlug);

  async function createRelease(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (preview || busy || !agentSlug || !parsed.manifest) return;
    const body = JSON.stringify(parsed.manifest);
    if (body.length > 1_000_000) {
      setError("The manifest exceeds the proxy's 1 MB request limit.");
      return;
    }
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const created = await requestJson<unknown>(
        `/api/v1/agents/${encodeURIComponent(agentId)}/releases`,
        {
          method: "POST",
          headers: {
            "Idempotency-Key": stableIdempotencyKey(
              createKey,
              JSON.stringify(parsed.manifest),
            ),
          },
          body,
        },
      );
      setResult(created);
      createKey.current = null;
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <SectionCard
        title="Create immutable release"
        description="The API validates the exact manifest, computes its digest, and assigns the version. Releases cannot be edited after creation."
      >
        {preview && agentFixture && (
          <StateMessage kind="info" title="Fixture preview is read-only">
            The editor uses the shared control manifest for this fixture agent.
            The example response below is not a created release.
          </StateMessage>
        )}
        {preview && !agentFixture && (
          <StateMessage kind="info" title="No fixture for this agent">
            Fixture preview does not substitute a record or release manifest.
          </StateMessage>
        )}
        {agent.status === "loading" && (
          <StateMessage kind="loading" title="Loading registered agent">
            The manifest slug is bound to the agent record.
          </StateMessage>
        )}
        {agent.status === "error" && (
          <StateMessage kind="error" title="Could not verify agent">
            {errorMessage(agent.error)}
          </StateMessage>
        )}
        {agent.status === "ready" && !agentSlug && (
          <StateMessage kind="empty" title="No agent slug returned">
            Release creation is unavailable until the registered agent record is
            loaded.
          </StateMessage>
        )}
        {error && (
          <div className="panel-content">
            <StateMessage kind="error" title="Release was not created">
              {error}
            </StateMessage>
          </div>
        )}
        <form
          className="job-form"
          onSubmit={createRelease}
          onChange={() => {
            setResult(null);
            setError(null);
          }}
        >
          <label className="field-label" htmlFor="release-manifest">
            Release manifest · {agentSlug || "agent not loaded"}
            <textarea
              id="release-manifest"
              className="text-area code-editor"
              value={manifestText}
              onChange={(event) => {
                setEdited(true);
                setManifestText(event.target.value);
                setResult(null);
                setError(null);
              }}
              rows={18}
              spellCheck={false}
              autoCapitalize="off"
              autoCorrect="off"
              disabled={!agentSlug || busy}
              aria-describedby="release-manifest-help"
            />
          </label>
          <div id="release-manifest-help" className="form-hint">
            Exact schema fields only. Do not include secrets or executable
            content. The API checks configured model and tool allowlists.
          </div>
          {!parsed.error && parsed.manifest && (
            <StateMessage kind="success" title="Manifest shape is valid">
              The release digest and server policy are still verified by the
              API.
            </StateMessage>
          )}
          {manifestText && parsed.error && (
            <StateMessage kind="error" title="Manifest needs correction">
              {parsed.error}
            </StateMessage>
          )}
          <div className="form-footer">
            <span className="quiet-copy">
              A successful request creates a new immutable version.
            </span>
            <button
              className="button button-primary"
              type="submit"
              disabled={
                preview ||
                busy ||
                !agentSlug ||
                !parsed.manifest ||
                result !== null
              }
            >
              {busy ? "Creating…" : "Create release"}
            </button>
          </div>
        </form>
      </SectionCard>
      {preview && agentFixture ? (
        <CreateResult
          title="Release response fixture"
          value={createFixtures.releaseResponse}
          preview
          hrefFor={(id) =>
            `/releases/${encodeURIComponent(id)}?preview=fixtures`
          }
        />
      ) : !preview && result !== null ? (
        <CreateResult
          title="Created release"
          value={result}
          hrefFor={(id) => `/releases/${encodeURIComponent(id)}`}
        />
      ) : null}
    </>
  );
}
