import React, { useEffect, useRef } from "react";
import {
  Alert,
  Badge,
  Button,
  Card,
  Textarea,
} from "../../components/ui/primitives";
export function Diff({
  value,
  truncatedMessage = "This diff is truncated. Inspect the full configuration before saving.",
}) {
  return (
    <>
      <pre
        className="max-h-96 overflow-auto rounded-lg border border-border bg-canvas p-3 text-xs"
        aria-label="Configuration diff"
      >
        {value.text
          ? value.text.split("\n").map((line, index) => (
              <span
                key={index}
                className={
                  line.startsWith("+") && !line.startsWith("+++")
                    ? "text-primary"
                    : line.startsWith("-") && !line.startsWith("---")
                      ? "text-destructive"
                      : ""
                }
              >
                {line}
                {"\n"}
              </span>
            ))
          : "No effective changes."}
      </pre>
      {value.truncated && <Alert>{truncatedMessage}</Alert>}
    </>
  );
}
export default function ConfigurationReview({
  review,
  busy,
  onSave,
  onCancel,
  children,
  actionNotice,
  saveBlocked = false,
  focusHeading = false,
}) {
  const heading = useRef(null);
  useEffect(() => {
    if (focusHeading) heading.current.focus();
  }, [focusHeading, review]);
  return (
    <Card className="space-y-4 p-4" aria-label="Configuration review">
      <div className="page-head">
        <h2 ref={heading} tabIndex={focusHeading ? -1 : undefined}>
          Review configuration changes
        </h2>
        <Badge>Valid</Badge>
      </div>
      <p>
        {review.source_diffs
          ? `Update ${review.source_diffs.length} configuration ${review.source_diffs.length === 1 ? "document" : "documents"}`
          : `${review.path} · ${review.existing ? "Update existing file" : "Create new file"}`}
      </p>
      {children}
      {review.warnings.map((message) => (
        <Alert key={message}>{message}</Alert>
      ))}
      <div className="flex flex-wrap gap-2">
        {review.sections
          .filter((s) => s.added.length + s.removed.length + s.changed.length)
          .map((s) => (
            <Badge key={s.section}>
              {s.section}: +{s.added.length} / −{s.removed.length} /{" "}
              {s.changed.length} changed
            </Badge>
          ))}
      </div>
      <h3>Source file {review.source_diffs ? "diffs" : "diff"}</h3>
      {review.source_diffs ? (
        review.source_diffs.map(({ path, diff }) => (
          <details key={path}>
            <summary>{path}</summary>
            <Diff value={diff} />
          </details>
        ))
      ) : (
        <Diff value={review.source_diff} />
      )}
      <details>
        <summary>Effective merged configuration diff</summary>
        <Diff value={review.effective_diff} />
      </details>
      <details>
        <summary>Preview merged configuration</summary>
        <Textarea
          aria-label="Proposed merged configuration"
          value={review.merged_yaml}
          readOnly
          rows={16}
        />
      </details>
      <p className="text-sm text-muted-foreground">
        {review.local
          ? review.managed
            ? "Saving stores a database revision. Activate saved changes applies it separately."
            : "Saving writes the source file. Reload configuration applies it separately."
          : "Saving uses this storage provider’s existing publication workflow."}
      </p>
      {actionNotice}
      <div className="row-actions">
        <Button
          disabled={busy || saveBlocked || !review.changed}
          onClick={onSave}
        >
          {busy ? "Saving…" : review.save_label}
        </Button>
        <Button variant="outline" disabled={busy} onClick={onCancel}>
          Back to editing
        </Button>
      </div>
    </Card>
  );
}
