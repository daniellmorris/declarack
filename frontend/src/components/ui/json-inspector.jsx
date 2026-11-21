import React, { useMemo, useState } from "react";
import { Braces, Copy, Download, X } from "lucide-react";
import { Alert, Button, Input } from "./primitives";

function summary(value) {
  if (Array.isArray(value)) return `Array (${value.length})`;
  if (value !== null && typeof value === "object")
    return `Object (${Object.keys(value).length})`;
  return JSON.stringify(value);
}
function matches(key, value, query) {
  return (
    !query ||
    key.toLowerCase().includes(query) ||
    JSON.stringify(value).toLowerCase().includes(query)
  );
}
function Branch({ name, value, query, depth = 0, expanded }) {
  const complex = value !== null && typeof value === "object";
  if (!matches(String(name), value, query)) return null;
  if (!complex)
    return (
      <div className="json-leaf">
        <strong>{name}: </strong>
        <span>{summary(value)}</span>
      </div>
    );
  const entries = Object.entries(value);
  return (
    <details
      className="json-branch"
      open={query ? true : expanded === null ? depth < 1 : expanded}
    >
      <summary>
        <strong>{name}</strong>{" "}
        <span className="text-muted-foreground">{summary(value)}</span>
      </summary>
      <div className="ml-3 border-l border-border pl-3">
        {entries.map(([key, item]) => (
          <Branch
            key={key}
            name={key}
            value={item}
            query={String(name).toLowerCase().includes(query) ? "" : query}
            depth={depth + 1}
            expanded={expanded}
          />
        ))}
      </div>
    </details>
  );
}
export default function JsonInspector({
  value,
  title = "Full Docker JSON",
  onClose,
}) {
  const [query, setQuery] = useState("");
  const [raw, setRaw] = useState(false);
  const [expanded, setExpanded] = useState(null);
  const [revision, setRevision] = useState(0);
  const [notice, setNotice] = useState("");
  const text = useMemo(() => JSON.stringify(value, null, 2), [value]);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setNotice("Full JSON copied.");
    } catch {
      setNotice(
        "Clipboard unavailable. Use the JSON text view to select and copy.",
      );
    }
  }
  function download() {
    const url = URL.createObjectURL(
      new Blob([text], { type: "application/json" }),
    );
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "declarack-inspect.json";
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <section
      className="json-inspector space-y-3 rounded-lg border border-border bg-canvas p-3"
      aria-label={title}
    >
      <div className="row-actions">
        <h2 className="mr-auto flex items-center gap-2 text-sm">
          <Braces className="size-4" />
          {title}
        </h2>
        <Button variant="outline" onClick={() => setRaw(!raw)}>
          {raw ? "Tree view" : "JSON text"}
        </Button>
        <Button
          variant="outline"
          title="Copy the complete JSON response"
          onClick={copy}
        >
          <Copy />
          Copy
        </Button>
        <Button
          variant="outline"
          title="Download the complete JSON response"
          onClick={download}
        >
          <Download />
          Download
        </Button>
        {onClose && (
          <Button
            variant="ghost"
            aria-label="Close JSON inspector"
            onClick={onClose}
          >
            <X />
          </Button>
        )}
      </div>
      {notice && <Alert>{notice}</Alert>}
      {!raw && (
        <div className="row-actions">
          <Input
            type="search"
            aria-label="Search JSON"
            placeholder="Search keys or values…"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <Button
            variant="outline"
            onClick={() => {
              setExpanded(!expanded);
              setRevision((v) => v + 1);
            }}
          >
            {expanded ? "Collapse" : "Expand"} all
          </Button>
        </div>
      )}
      {raw ? (
        <pre className="json-text" tabIndex={0}>
          {text}
        </pre>
      ) : (
        <div className="json-tree" key={revision}>
          {Object.entries(value ?? {})
            .filter(([key, item]) => matches(key, item, query.toLowerCase()))
            .map(([key, item]) => (
              <Branch
                key={key}
                name={key}
                value={item}
                query={query.toLowerCase()}
                expanded={expanded}
              />
            ))}
        </div>
      )}
    </section>
  );
}
export function StructuredValue({ value }) {
  if (value !== null && typeof value === "object")
    return (
      <details>
        <summary className="cursor-pointer text-primary">
          {summary(value)}
        </summary>
        <JsonInspector value={value} title="Field JSON" />
      </details>
    );
  return value == null || value === "" ? "—" : String(value);
}
