import React, { useState } from "react";
import { X } from "lucide-react";
import JsonInspector, { StructuredValue } from "./json-inspector";
import { Alert, Button } from "./primitives";
import ConfirmationDialog from "./confirmation-dialog";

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
          {result.viewer === "json" &&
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
