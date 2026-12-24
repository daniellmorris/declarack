import React, { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import JsonInspector, { StructuredValue } from "./json-inspector";
import { Alert, Button } from "./primitives";
import ConfirmationDialog from "./confirmation-dialog";

function LogOutput({ initial, refresh, expanded }) {
  const viewport = useRef(null);
  const [logs, setLogs] = useState(initial || "");
  const [following, setFollowing] = useState(false);
  const [filter, setFilter] = useState("");
  const [timestamps, setTimestamps] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!following || !refresh) return;
    let cancelled = false;
    let timer;
    async function poll() {
      try {
        const value = await refresh();
        if (cancelled) return;
        setLogs(value || "");
        setError("");
        timer = setTimeout(poll, 5000);
      } catch (reason) {
        if (!cancelled) {
          setError(reason.message);
          setFollowing(false);
        }
      }
    }
    timer = setTimeout(poll, 0);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [following, refresh]);

  useEffect(() => {
    if (following && viewport.current) {
      viewport.current.scrollTop = viewport.current.scrollHeight;
    }
  }, [following, logs]);

  const query = filter.toLowerCase();
  const lines = logs
    .split("\n")
    .filter((line) => line.toLowerCase().includes(query));
  const text = timestamps
    ? lines.join("\n")
    : lines
        .map((line) => line.replace(/^\d{4}-\d{2}-\d{2}T\S+\s/, ""))
        .join("\n");
  return (
    <>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        {refresh && (
          <Button variant="outline" onClick={() => setFollowing(!following)}>
            {following ? "Pause" : "Follow logs"}
          </Button>
        )}
        <input
          className="rounded border border-border bg-canvas px-2 py-1 text-sm"
          aria-label="Filter logs"
          placeholder="Filter logs"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
        />
        <label className="flex items-center gap-1 text-sm">
          <input
            type="checkbox"
            checked={timestamps}
            onChange={(event) => setTimestamps(event.target.checked)}
          />
          Timestamps
        </label>
      </div>
      {error && <p role="alert">{error}</p>}
      <pre
        ref={viewport}
        className={`max-w-full whitespace-pre-wrap break-words text-xs ${expanded ? "" : "max-h-96 overflow-auto"}`}
      >
        {text || (query ? "No matching lines." : "No logs returned.")}
      </pre>
    </>
  );
}

export function ActionOutput({ result, onClose }) {
  const [fullHeight, setFullHeight] = useState(false);
  if (!result) return null;
  return (
    <section
      aria-label={result.title + " result"}
      className="action-output min-w-0 space-y-3 rounded-lg border border-border bg-canvas p-3"
    >
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-semibold">{result.title}</h3>
        <div className="flex items-center gap-2">
          {result.state === "ready" && (
            <Button
              variant="ghost"
              aria-pressed={fullHeight}
              onClick={() => setFullHeight(!fullHeight)}
            >
              {fullHeight ? "Limit height" : "Expand height"}
            </Button>
          )}
          <Button
            variant="ghost"
            aria-label={"Close " + result.title + " result"}
            onClick={onClose}
          >
            <X className="size-4" />
          </Button>
        </div>
      </div>
      {result.state === "loading" ? (
        <p role="status">Loading result…</p>
      ) : result.state === "error" ? (
        <Alert role="alert" variant="destructive">
          {result.error}
        </Alert>
      ) : (
        <div
          className={
            fullHeight
              ? "min-w-0 overflow-auto"
              : "max-h-[80vh] min-w-0 overflow-auto"
          }
        >
          {result.viewer === "logs" ? (
            <LogOutput
              key={result.request}
              initial={result.value}
              refresh={result.refresh}
              expanded={fullHeight}
            />
          ) : result.viewer === "json" &&
            result.value !== null &&
            typeof result.value === "object" ? (
            <JsonInspector value={result.value} title="Result JSON" />
          ) : result.viewer === "structured" &&
            result.value !== null &&
            typeof result.value === "object" ? (
            <dl className="grid gap-3 sm:grid-cols-2">
              {Object.entries(result.value).map(([key, value]) => (
                <div className="min-w-0" key={key}>
                  <dt className="text-xs text-muted-foreground">{key}</dt>
                  <dd className="break-words text-sm">
                    <StructuredValue value={value} />
                  </dd>
                </div>
              ))}
            </dl>
          ) : (
            <pre className="max-w-full whitespace-pre-wrap break-words text-xs">
              {result.viewer === "json"
                ? (JSON.stringify(result.value, null, 2) ??
                  "No output returned.")
                : result.value == null || result.value === ""
                  ? "No output returned."
                  : typeof result.value === "object"
                    ? JSON.stringify(result.value, null, 2)
                    : String(result.value)}
            </pre>
          )}
        </div>
      )}
    </section>
  );
}

export default function PageActionOutput({ result, onClose }) {
  if (!result) return null;
  const output = <ActionOutput result={result} onClose={onClose} />;
  return result.placement === "dialog" ? (
    <ConfirmationDialog title={result.title} busy={false} onCancel={onClose}>
      {output}
    </ConfirmationDialog>
  ) : (
    output
  );
}
