import { isRecord } from "@/lib/api";
import { displayValue, labelForKey, redactedJson } from "@/lib/records";

function isComplex(value: unknown): boolean {
  return Array.isArray(value) || isRecord(value);
}

export function JsonValue({
  value,
  field,
}: {
  value: unknown;
  field?: string;
}) {
  if (field && /(token|secret|password|api.?key|authorization)/i.test(field)) {
    return <span className="redacted-value">Redacted</span>;
  }
  if (!isComplex(value))
    return <span className="value-text">{displayValue(value)}</span>;

  return (
    <details className="nested-value">
      <summary>
        {Array.isArray(value) ? `${value.length} items` : "View object"}
      </summary>
      <pre>{redactedJson(value)}</pre>
    </details>
  );
}

export function RawResponse({ value }: { value: unknown }) {
  return (
    <details className="raw-response">
      <summary>Raw API response</summary>
      <pre>{redactedJson(value)}</pre>
    </details>
  );
}

export function ObjectFields({ value }: { value: unknown }) {
  if (!isRecord(value)) {
    return (
      <div className="json-value-block">
        <JsonValue value={value} />
      </div>
    );
  }
  const entries = Object.entries(value);
  if (entries.length === 0)
    return <p className="quiet-copy">No fields returned.</p>;

  return (
    <div className="record-fields">
      {entries.map(([key, child]) => (
        <div className="record-field" key={key}>
          <span className="record-key">{labelForKey(key)}</span>
          <div className="record-value">
            <JsonValue value={child} field={key} />
          </div>
        </div>
      ))}
    </div>
  );
}
