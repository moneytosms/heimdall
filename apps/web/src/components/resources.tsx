"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { useCallback, useEffect, useState } from "react";
import { usePreviewMode } from "@/components/preview-context";
import { JsonValue, ObjectFields, RawResponse } from "@/components/json-view";
import { PageHeader, SectionCard, StateMessage } from "@/components/page";
import { errorMessage, isRecord, requestJson } from "@/lib/api";
import { listItems, recordId, labelForKey } from "@/lib/records";

export type ResourceState =
  | { status: "loading" }
  | { status: "error"; error: unknown }
  | { status: "ready"; data: unknown };

export function useResource(path: string | null, fixture?: unknown) {
  const preview = usePreviewMode();
  const [generation, setGeneration] = useState(0);
  const key = `${path ?? "no-path"}:${generation}`;
  const [stored, setStored] = useState<{
    key: string;
    state: ResourceState;
  }>({ key: "", state: { status: "loading" } });

  useEffect(() => {
    if (preview || !path) return;

    let cancelled = false;
    requestJson<unknown>(path)
      .then((data) => {
        if (!cancelled) setStored({ key, state: { status: "ready", data } });
      })
      .catch((error: unknown) => {
        if (!cancelled) setStored({ key, state: { status: "error", error } });
      });

    return () => {
      cancelled = true;
    };
  }, [key, path, preview]);

  const retry = useCallback(() => setGeneration((value) => value + 1), []);
  const state: ResourceState = preview
    ? { status: "ready", data: fixture }
    : !path
      ? { status: "ready", data: undefined }
      : stored.key === key
        ? stored.state
        : { status: "loading" };
  return { ...state, retry, preview };
}

function hasRows(value: unknown): value is Record<string, unknown>[] {
  const rows = listItems(value);
  return rows !== null && rows.every(isRecord);
}

export function RecordTable({
  data,
  hrefFor,
}: {
  data: unknown;
  hrefFor?: (row: Record<string, unknown>) => string | null;
}) {
  const preview = usePreviewMode();
  if (!hasRows(data)) return null;
  const rows = listItems(data) as Record<string, unknown>[];
  if (rows.length === 0) return null;
  const columns = Array.from(new Set(rows.flatMap((row) => Object.keys(row))));

  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column} scope="col">
                {labelForKey(column)}
              </th>
            ))}
            {hrefFor && (
              <th scope="col">
                <span className="sr-only">Open record</span>
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => {
            const baseHref = hrefFor?.(row) ?? null;
            const href =
              baseHref && preview ? `${baseHref}?preview=fixtures` : baseHref;
            return (
              <tr key={recordId(row) ?? index}>
                {columns.map((column) => (
                  <td key={column}>
                    <JsonValue value={row[column]} field={column} />
                  </td>
                ))}
                {hrefFor && (
                  <td className="table-open-cell">
                    {href ? (
                      <Link className="text-link" href={href}>
                        Open
                      </Link>
                    ) : (
                      <span className="quiet-copy">—</span>
                    )}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function ResourcePanel({
  title,
  description,
  path,
  fixture,
  emptyTitle = "No records returned",
  emptyDescription = "The API returned an empty result.",
  hrefFor,
  children,
}: {
  title: string;
  description?: string;
  path: string | null;
  fixture?: unknown;
  emptyTitle?: string;
  emptyDescription?: string;
  hrefFor?: (row: Record<string, unknown>) => string | null;
  children?: (data: unknown) => ReactNode;
}) {
  const resource = useResource(path, fixture);
  return (
    <SectionCard title={title} description={description}>
      {resource.status === "loading" && (
        <StateMessage kind="loading" title="Loading API response">
          Waiting for the configured Heimdall API.
        </StateMessage>
      )}
      {resource.status === "error" && (
        <StateMessage
          kind="error"
          title="Could not load this resource"
          action={
            <button
              className="button button-secondary button-small"
              onClick={resource.retry}
              type="button"
            >
              Retry
            </button>
          }
        >
          {errorMessage(resource.error)}
        </StateMessage>
      )}
      {resource.status === "ready" && resource.data === undefined && (
        <StateMessage
          kind="empty"
          title={resource.preview ? "No fixture for this resource" : emptyTitle}
        >
          {resource.preview
            ? "Fixture preview does not invent this record."
            : emptyDescription}
        </StateMessage>
      )}
      {resource.status === "ready" && resource.data !== undefined && (
        <>
          {children ? (
            children(resource.data)
          ) : hasRows(resource.data) ? (
            listItems(resource.data)?.length ? (
              <RecordTable data={resource.data} hrefFor={hrefFor} />
            ) : (
              <StateMessage
                kind="empty"
                title={resource.preview ? "No fixture records" : emptyTitle}
              >
                {resource.preview
                  ? "No records are defined in the shared fixtures."
                  : emptyDescription}
              </StateMessage>
            )
          ) : (
            <ObjectFields value={resource.data} />
          )}
          <RawResponse value={resource.data} />
        </>
      )}
    </SectionCard>
  );
}

export function ResourcePage({
  title,
  description,
  path,
  fixture,
  eyebrow,
  hrefFor,
}: {
  title: string;
  description: string;
  path: string;
  fixture?: unknown;
  eyebrow?: string;
  hrefFor?: (row: Record<string, unknown>) => string | null;
}) {
  const resource = useResource(path, fixture);
  return (
    <>
      <PageHeader eyebrow={eyebrow} title={title} description={description} />
      {resource.status === "loading" && (
        <StateMessage kind="loading" title="Loading API response">
          Waiting for the configured Heimdall API.
        </StateMessage>
      )}
      {resource.status === "error" && (
        <StateMessage
          kind="error"
          title="Could not load this resource"
          action={
            <button
              className="button button-secondary button-small"
              onClick={resource.retry}
              type="button"
            >
              Retry
            </button>
          }
        >
          {errorMessage(resource.error)}
        </StateMessage>
      )}
      {resource.status === "ready" && resource.data === undefined && (
        <StateMessage
          kind="empty"
          title={
            resource.preview
              ? "No fixture for this resource"
              : "No records returned"
          }
        >
          {resource.preview
            ? "Fixture preview does not invent this record."
            : "The API returned an empty result."}
        </StateMessage>
      )}
      {resource.status === "ready" && resource.data !== undefined && (
        <SectionCard
          title="API response"
          description={
            resource.preview
              ? "Shared contract fixture"
              : "Current response from the Heimdall API"
          }
        >
          {hasRows(resource.data) ? (
            listItems(resource.data)?.length ? (
              <RecordTable data={resource.data} hrefFor={hrefFor} />
            ) : (
              <StateMessage kind="empty" title="No records returned">
                The API returned an empty list.
              </StateMessage>
            )
          ) : (
            <ObjectFields value={resource.data} />
          )}
          <RawResponse value={resource.data} />
        </SectionCard>
      )}
    </>
  );
}

export function ApiReadinessCard() {
  const resource = useResource("/api/health/ready");
  return (
    <SectionCard
      title="API readiness"
      description="Live dependency and migration status from the backend."
    >
      {resource.status === "loading" && (
        <StateMessage kind="loading" title="Checking readiness">
          Reading backend readiness through the server proxy.
        </StateMessage>
      )}
      {resource.status === "error" && (
        <StateMessage
          kind="error"
          title="Readiness unavailable"
          action={
            <button
              className="button button-secondary button-small"
              onClick={resource.retry}
              type="button"
            >
              Retry
            </button>
          }
        >
          {errorMessage(resource.error)}
        </StateMessage>
      )}
      {resource.status === "ready" && resource.data === undefined && (
        <StateMessage kind="info" title="No readiness fixture">
          Fixture preview does not substitute service health.
        </StateMessage>
      )}
      {resource.status === "ready" && resource.data !== undefined && (
        <ObjectFields value={resource.data} />
      )}
    </SectionCard>
  );
}

export function ResourceCount({
  label,
  path,
  href,
}: {
  label: string;
  path: string;
  href: string;
}) {
  const resource = useResource(path);
  const count =
    resource.status === "ready"
      ? (listItems(resource.data)?.length ?? null)
      : null;
  return (
    <Link className="count-card" href={href}>
      <span>{label}</span>
      <strong>{resource.status === "error" ? "—" : (count ?? "…")}</strong>
      <small>
        {resource.status === "error"
          ? "API unavailable"
          : "Current API response"}
      </small>
    </Link>
  );
}

export function OperationData({ value }: { value: unknown }) {
  if (!isRecord(value)) return <ObjectFields value={value} />;
  return <ObjectFields value={value} />;
}
