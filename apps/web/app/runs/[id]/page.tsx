"use client";

import { useParams } from "next/navigation";
import { JsonValue } from "@/components/json-view";
import { PageHeader, StateMessage } from "@/components/page";
import { ResourcePanel } from "@/components/resources";
import { isRecord, isUuid } from "@/lib/api";

function traceEvents(value: unknown): Record<string, unknown>[] {
  if (!isRecord(value)) return [];
  const candidates = Object.values(value).filter(Array.isArray);
  for (const candidate of candidates) {
    const events = candidate.filter(isRecord);
    if (
      events.length > 0 &&
      events.every(
        (event) =>
          "sequence" in event && "type" in event && "timestamp" in event,
      )
    ) {
      return events;
    }
  }
  return [];
}

function RunRecord({ data }: { data: unknown }) {
  const events = traceEvents(data);
  if (events.length === 0)
    return (
      <StateMessage kind="info" title="No trace events returned">
        The API response contains no event list matching the declared trace
        shape.
      </StateMessage>
    );
  return (
    <div className="timeline" aria-label="Run trace">
      {events.map((event, index) => (
        <article
          className="timeline-item"
          key={`${String(event.sequence)}-${index}`}
        >
          <time>
            {typeof event.timestamp === "string"
              ? event.timestamp
              : "Timestamp unavailable"}
          </time>
          <strong>
            {typeof event.type === "string"
              ? event.type.replaceAll("_", " ")
              : "Event"}
          </strong>
          {event.payload !== undefined && (
            <pre>
              <JsonValue value={event.payload} />
            </pre>
          )}
        </article>
      ))}
    </div>
  );
}

export default function RunRoute() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  if (!isUuid(id))
    return (
      <StateMessage kind="error" title="Invalid run ID">
        Run IDs use the UUID format.
      </StateMessage>
    );
  return (
    <div className="page-stack">
      <PageHeader
        eyebrow="EXECUTION TRACE"
        title="Run detail"
        description={`Run ID · ${id}. Trace data is sanitized and returned by the backend.`}
      />
      <ResourcePanel
        title="Run record and trace"
        description="Immutable release link, assignment provenance and observable events."
        path={`/api/v1/runs/${encodeURIComponent(id)}`}
      >
        {(data) => <RunRecord data={data} />}
      </ResourcePanel>
    </div>
  );
}
