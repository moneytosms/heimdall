import Link from "next/link";
import { RawResponse } from "@/components/json-view";
import { SectionCard, StateMessage } from "@/components/page";
import { isRecord, isUuid } from "@/lib/api";

export function CreateResult({
  title,
  value,
  preview = false,
  hrefFor,
}: {
  title: string;
  value: unknown;
  preview?: boolean;
  hrefFor?: (id: string) => string;
}) {
  const id = isRecord(value) && typeof value.id === "string" ? value.id : null;
  const href = id && isUuid(id) && hrefFor ? hrefFor(id) : null;
  return (
    <SectionCard
      title={title}
      description={
        preview
          ? "Shared contract fixture. No resource was created."
          : "API response received from the configured Heimdall server."
      }
    >
      <div className="panel-content">
        <StateMessage
          kind={preview ? "info" : "success"}
          title={preview ? "Fixture example only" : "Request completed"}
        >
          {href && (
            <Link className="text-link" href={href}>
              {preview ? "Open fixture record" : "Open created record"}
            </Link>
          )}
        </StateMessage>
        <RawResponse value={value} />
      </div>
    </SectionCard>
  );
}
